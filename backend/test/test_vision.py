import json
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

from httpx import ASGITransport, AsyncClient, Request, Response
from PIL import Image
from sqlalchemy import event

from api import guest
from config.config_info import settings
from core.agent.contracts import AgentError
from core.auth.jwt import TokenData, get_current_user
from core.databases import ChatSession, get_db
from core.llm import router, vision
from core.rag.base import Passage
from integration import test_run_service
from main import app
from services.agent import history, service
from services.agent.events import trace_payload
from services.chat import images
from services.guest.limiter import GuestLimiter


def sample(fmt='PNG', size=(20, 10), **options):
    output = BytesIO()
    Image.new('RGBA' if fmt == 'PNG' else 'RGB', size).save(output, fmt, **options)
    return output.getvalue()


def observed(**overrides):
    fields = dict(is_relic=True, scene_type='exhibition_label', image_quality='clear', confidence='high',
                  label_text='后母戊鼎 商代', candidate_names=['后母戊鼎'], dynasty_guess='商代', category='鼎',
                  material='青铜', museum_hint='中国国家博物馆', visual_features=[], search_query='后母戊鼎',
                  non_relic_reason='')
    return vision.Observation(**{**fields, **overrides})


class Images(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp_path = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(settings, 'CHAT_UPLOAD_DIR', str(self.tmp_path)))
        self.enterContext(patch.object(settings, 'VLM_MODEL', 'test-vlm'))
        self.client = await self.enterAsyncContext(AsyncClient(transport=ASGITransport(app=app),
                                                              base_url='http://test'))
        self.limiter = GuestLimiter(10, 50)
        self.enterContext(patch.object(guest, 'limiter', self.limiter))
        self.enterContext(patch.object(guest, 'public_snapshot', return_value=()))
        self.headers = {'X-Guest-Id': str(uuid4())}

    async def send(self, raw=None, mode=5, **kwargs):
        return await self.client.post('/v1/api/chat/guest/stream', headers=self.headers,
                                      data={'payload': json.dumps(dict(content='', session_type=mode, **kwargs))},
                                      files={'image': ('not-trusted.jpg', sample() if raw is None else raw)})

    async def quota(self):
        return (await self.client.get('/v1/api/chat/guest/quota', headers=self.headers)).json()

    async def test_clean_and_strip(self):
        exif = Image.Exif()
        exif[274], exif[272] = 6, 'Private camera'
        raw = sample('JPEG', (3200, 1600), exif=exif) + b'<script>'
        jpeg, meta = await images.prepare_image(raw)
        self.assertEqual(meta, dict(width=800, height=1600, size=len(jpeg)))
        self.assertNotIn(b'<script>', jpeg)
        self.assertFalse(Image.open(BytesIO(jpeg)).getexif())
        for fmt in ('PNG', 'WEBP'):
            jpeg, _ = await images.prepare_image(sample(fmt))
            pic = Image.open(BytesIO(jpeg))
            self.assertEqual((pic.format, pic.mode), ('JPEG', 'RGB'))
            if fmt == 'PNG':
                self.assertGreater(min(pic.getpixel((2, 2))), 230)
        self.assertFalse(list(self.tmp_path.iterdir()))

    async def test_invalid_unconfigured_and_oversize_are_free(self):
        with patch.object(settings, 'VLM_MODEL', ' '):
            self.assertFalse((await self.quota())['vision_enabled'])
            r = await self.send()
            self.assertEqual((r.status_code, r.json()['error']['code']), (503, 'vision_unconfigured'))
        for raw in (b'<html>', b'<svg/>', b'', sample('GIF')):
            r = await self.send(raw)
            self.assertEqual((r.status_code, r.json()['error']['code']), (400, 'invalid_image'))
        r = await self.send(b'x' * (images.MAX_BYTES + 1))
        self.assertEqual((r.status_code, r.json()['error']['code']), (413, 'image_too_large'))
        self.assertEqual((await self.send(mode=3)).status_code, 422)
        self.assertEqual((await self.quota())['used'], 0)
        self.assertFalse(self.limiter.active)

    async def test_json_contract_and_redaction(self):
        raw = '```json\n' + observed(label_text='字' * 300).model_dump_json() + '\n```'
        result = vision.parse_observation(raw)
        self.assertEqual(len(result.summary), 120)
        self.assertIn('纹饰', result.verify_query('纹饰有什么意义'))
        for invalid in ('no', '{}', raw.replace('true', '"true"'), raw.replace('字', 'base64,')):
            with self.assertRaisesRegex(AgentError, 'vision_parse_error'):
                vision.parse_observation(invalid)
        for kind in ('tool.finished', 'vision.analyzed'):
            safe = trace_payload(kind, dict(name='vlm.analyze', summary='商代', image='base64', raw='bad'), set())
            self.assertEqual(safe['summary'], '商代')
            self.assertFalse({'image', 'raw'} & safe.keys())

    async def test_vlm_protocol_and_failures_refunded(self):
        with patch.object(vision, 'AsyncOpenAI') as constructor:
            api = constructor.return_value.__aenter__.return_value
            api.with_options = Mock()
            create = AsyncMock()
            api.with_options.return_value.chat.completions.create = create
            limited = vision.RateLimitError('busy', body=None, response=Response(
                429, request=Request('POST', 'http://test')))
            for code, failure in [('vision_timeout', TimeoutError()), ('vision_error', RuntimeError('private')),
                                  ('vision_rate_limited', limited),
                                  ('vision_parse_error', None)]:
                create.side_effect = failure
                create.return_value.choices = []
                response = await self.send()
                self.assertIn(code, response.text)
                self.assertNotIn('private', response.text)
                self.assertNotIn('base64', response.text)
                quota = await self.quota()
                self.assertEqual((quota['remaining'], quota['vision_remaining']), (10, 3))
            api.with_options.assert_called_with(max_retries=0, timeout=settings.VLM_TIMEOUT)
            options = create.await_args.kwargs
            self.assertNotIn('extra_body', options)
            self.assertEqual(options['model'], 'test-vlm')
            image = options['messages'][0]['content'][1]['image_url']
            self.assertTrue(image['url'].startswith('data:image/jpeg;base64,'))
            self.assertEqual(image['detail'], 'auto')

    async def test_short_circuit_and_subquota(self):
        with patch.object(router, 'analyze_relic_image') as analyze, patch.object(router, 'smart_answer') as smart:
            for i in range(3):
                analyze.return_value = observed(is_relic=False) if i else observed(
                    image_quality='blurry', label_text='', candidate_names=[' '])
                response = await self.send()
                self.assertIn('vision.analyzed', response.text)
                self.assertIn('反光', response.text)
                self.assertEqual(response.headers['X-Guest-Vision-Remaining'], str(2-i))
                self.assertEqual(response.headers['X-Guest-Remaining'], str(9-i))
            r = await self.send()
            self.assertEqual((r.status_code, r.json()['error']['code']), (429, 'guest_vision_quota_exceeded'))
            smart.assert_not_called()
        self.assertEqual((await self.quota())['remaining'], 7)
        self.assertFalse(list(self.tmp_path.iterdir()))
        self.limiter.vision_ip_limit = 3
        self.headers['X-Guest-Id'] = str(uuid4())
        self.assertEqual((await self.send()).status_code, 429)
        self.assertTrue((await self.limiter.charge('other', '127.0.0.1'))[0])

    async def test_total_limit_ip_race_and_midnight_refund(self):
        limit = GuestLimiter(2, 10, 3, 1)
        for name in ('a', 'b'):
            self.assertIsNone((await limit.reserve(name, 'ip', vision=True))[0])
        self.assertTrue((await limit.charge('a', 'ip', vision=True))[0])
        self.assertFalse((await limit.charge('b', 'ip', vision=True))[0])
        self.assertTrue((await limit.charge('b', 'ip'))[0])
        self.assertEqual((await limit.quota('b', 'ip'))['vision_remaining'], 0)
        await limit.refund('a', 'ip', vision=True)
        self.assertEqual((await limit.quota('b', 'ip'))['vision_remaining'], 1)
        await limit.charge('a', 'ip', vision=True)
        limit.day = None
        await limit.charge('c', 'ip', vision=True)
        await limit.refund('a', 'ip', vision=True)
        self.assertEqual((await limit.quota('a', 'ip'))['vision_remaining'], 0)

    async def test_verify_routes_evidence_and_empty(self):
        prompts = []

        async def generate(messages, **kwargs):
            prompts.append(messages[0]['content'])
            yield '核验'

        self.enterContext(patch.object(router.ai_llm, 'get_streaming_response', generate))
        analyze = self.enterContext(patch.object(router, 'analyze_relic_image', return_value=observed()))
        docs = self.enterContext(patch.object(router, 'search_docs', return_value=[]))
        graph = self.enterContext(patch.object(router, 'search_graph', return_value=[]))
        r = await self.send()
        self.assertIn('核验', r.text)
        self.assertIn('后母戊鼎', docs.await_args.args[0])
        graph.assert_awaited_once()
        self.assertIn('### 画面初步观察', prompts[0])
        self.assertIn('### 馆藏权威核验', prompts[0])
        self.assertIn('编号资料：\n无', prompts[0])
        analyze.return_value = observed(museum_hint='大英博物馆')
        hit = Passage('id', 'doc', 'rev', '商鼎', '青铜', 'L1', source_type='public_knowledge')
        docs.return_value = router.passage_evidence([hit])
        self.assertIn('evidence.ready', (await self.send()).text)
        self.assertEqual(graph.await_count, 2)
        self.assertIn('[1]', prompts[-1])
        self.assertNotIn('大英', docs.await_args.args[0])
        await self.send(source_mode='public_kb')
        self.assertEqual(graph.await_count, 2)
        self.assertEqual(router.vision_route('青铜器', 'auto')[0], 'both')
        self.assertEqual(router.vision_route('国博', 'personal_kb')[0], 'personal_kb')
        self.assertTrue(router.outside_public_collection('陕西历史博物馆'))
        self.assertTrue(router.outside_public_collection('上海博物馆'))
        self.assertTrue(router.outside_public_collection('出土青铜器', '地方博物馆'))
        self.assertTrue(router.outside_public_collection('能否查国博资料', '故宫博物院'))

    async def test_outside_venue_cannot_become_a_public_match(self):
        async def generate(messages, **kwargs):
            self.assertIn('编号资料：\n无', messages[0]['content'])
            yield '仅供参考'

        with patch.object(router, 'analyze_relic_image', return_value=observed(museum_hint='故宫博物院')), \
                patch.object(router.ai_llm, 'get_streaming_response', generate), \
                patch.object(router, 'search_docs') as docs, patch.object(router, 'search_graph') as graph:
            self.assertIn('仅供参考', (await self.send()).text)
            docs.assert_not_called()
            graph.assert_not_called()

    async def test_authenticated_history_ownership_rollback_and_deletion(self):
        # Reuse only the isolated SQLite fixture, never the MySQL setup.
        class LocalDB:
            addClassCleanup = self.addCleanup
        test_run_service.Runs.setup_sqlite.__func__(LocalDB)
        factory = LocalDB.db
        self.enterContext(patch.object(service, 'db', factory))
        self.enterContext(patch.object(router, 'analyze_relic_image', return_value=observed()))
        self.enterContext(patch.object(router, 'search_graph', return_value=[]))
        self.enterContext(patch.object(router, 'search_docs', return_value=[]))

        async def generated(messages, **kwargs):
            yield '画面初步观察与馆藏权威核验'

        self.enterContext(patch.object(router.ai_llm, 'get_streaming_response', generated))
        self.addCleanup(app.dependency_overrides.clear)

        def isolated():
            with factory() as db:
                yield db

        app.dependency_overrides[get_db] = isolated
        app.dependency_overrides[get_current_user] = lambda: TokenData(user_id=1)
        with factory.begin() as db:
            db.add_all([ChatSession(id=i, user_id=1, type=i) for i in range(1, 6)])

        async def send(sid=5):
            return await self.client.post(f'/v1/api/chat/sessions/{sid}/stream?trace=true',
                                          files={'image': ('a.jpg', sample())}, data={'payload': '{}'})
        for mode in range(1, 5):
            r = await send(mode)
            self.assertEqual((r.status_code, r.json()['error']['code']), (422, 'vision_requires_smart_mode'))
        with patch.object(settings, 'VLM_MODEL', ''):
            self.assertEqual((await send()).status_code, 503)
        with patch.object(service, 'create', side_effect=images.RunError(409, 'run_active')):
            self.assertEqual((await send()).status_code, 409)
            self.assertFalse(list(self.tmp_path.rglob('*.jpg')))
        r = await send()
        self.assertIn('run.completed', r.text)
        url = '/v1/api/chat/sessions/5'
        user, answer = (await self.client.get(url)).json()['data']['messages']
        self.assertEqual(user['content'], vision.DEFAULT_QUESTION)
        self.assertEqual(user['image'], answer['usage']['image'])
        self.assertIn('后母戊鼎', answer['usage']['vision']['summary'])
        statements = []
        with factory() as db:
            event.listen(db.connection(), 'before_cursor_execute', lambda *args: statements.append(args[2]))
            history(db, 5)
        self.assertEqual(len(statements), 2)
        path = '/v1/api' + user['image']['url']
        response = await self.client.get(path)
        self.assertEqual(response.headers['content-type'], 'image/jpeg')
        self.assertEqual(response.headers['x-content-type-options'], 'nosniff')
        self.assertEqual(response.headers['cache-control'], 'private, max-age=86400')
        app.dependency_overrides[get_current_user] = lambda: TokenData(user_id=2)
        self.assertEqual((await self.client.get(path)).status_code, 404)
        app.dependency_overrides[get_current_user] = lambda: TokenData(user_id=1)
        for bad in ('../1/' + user['image']['id'], 'A' * 32, '0' * 32 + '.jpg'):
            with self.assertRaises(images.RunError):
                await images.read_image(1, bad)
        with patch.object(router, 'decide', return_value=('鼎', 'public_kb', '查询', False)) as decide:
            await self.client.post(url + '/stream?trace=true', json={'content': '它在哪里？'})
            self.assertIn('[用户上传文物图识别线索：后母戊鼎', decide.await_args.args[1][0]['content'])
        self.assertEqual((await self.client.get(url)).json()['data']['messages'][0]['content'], vision.DEFAULT_QUESTION)
        self.assertEqual((await self.client.delete(url)).json()['code'], 200)
        self.assertFalse(list(self.tmp_path.rglob('*.jpg')))
        self.assertEqual((await self.client.get(path)).status_code, 404)
