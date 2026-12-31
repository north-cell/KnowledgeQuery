import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from httpx import ASGITransport, AsyncClient, Request, Response
from openai import APITimeoutError, InternalServerError, RateLimitError

from api import guest
from config.config_info import settings
from core.auth.jwt import TokenData, get_current_user
from core.llm import audio
from main import app
from services.guest.limiter import GuestLimiter

BASE = '/v1/api/chat'
GUEST = BASE + '/guest'
ASR = '/audio/transcribe'
WEBM = b'\x1a\x45\xdf\xa3'


class AudioASRTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.enterContext(patch.object(settings, 'ASR_MODEL', 'test-asr'))
        self.enterContext(patch.object(settings, 'ASR_MAX_BYTES', 4 * 1024 * 1024))
        self.enterContext(patch.multiple(settings, ASR_API_KEY='', ASR_BASE_URL='',
                                         AIHUBMIX_API_KEY='test-key', AIHUBMIX_BASE_URL='https://upstream.example/v1'))
        self.limiter = GuestLimiter(10, 50, asr_limit=10, asr_ip_limit=50)
        self.enterContext(patch.object(guest, 'limiter', self.limiter))
        self.client = await self.enterAsyncContext(AsyncClient(
            transport=ASGITransport(app=app), base_url='http://test',
        ))
        self.id = uuid4()
        self.headers = {'X-Guest-Id': str(self.id)}
        self.openai = self.enterContext(patch.object(audio, 'AsyncOpenAI'))
        api = self.openai.return_value.__aenter__.return_value
        self.create = AsyncMock(return_value=SimpleNamespace(text='  请介绍青花瓷。\n'))
        api.audio.transcriptions.create = self.create

    async def send(self, data=WEBM, url=GUEST + ASR, headers=None):
        return await self.client.post(url, headers=self.headers if headers is None else headers,
                                      files={'audio': ('../../file.svg', data, 'image/svg+xml')})

    async def quota(self):
        response = await self.client.get(GUEST + '/quota', headers=self.headers)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def assert_error(self, response, status, code):
        self.assertEqual((response.status_code, response.json()['error']['code']), (status, code))

    async def test_unconfigured_precedes_parsing_and_charging(self):
        with patch.object(settings, 'ASR_MODEL', '  '):
            self.assert_error(await self.send(b''), 503, 'asr_unconfigured')
            quota = await self.quota()
            self.assertFalse(quota['asr_enabled'])
            self.assertEqual((quota['asr_limit'], quota['asr_remaining'], quota['remaining']), (10, 10, 10))
        self.create.assert_not_called()

    async def test_streaming_hard_limit_stops_before_next_body_chunk(self):
        boundary = 'audio-limit'

        async def payload():
            yield (f'--{boundary}\r\nContent-Disposition: form-data; name="audio"; filename="large"\r\n'
                   '\r\n').encode()
            yield WEBM + b'x' * (settings.ASR_MAX_BYTES - len(WEBM))
            yield b'x'
            self.fail('the parser read beyond the audio limit')

        response = await self.client.post(GUEST + ASR, content=payload(), headers={
            **self.headers, 'Content-Type': f'multipart/form-data; boundary={boundary}',
        })
        self.assert_error(response, 413, 'audio_too_large')
        self.create.assert_not_called()
        self.assertEqual((await self.quota())['asr_remaining'], 10)

    async def test_invalid_payloads_and_identity_are_free(self):
        for data in (b'', b'<html>hi</html>', b'<svg/>', b'\x89PNG\r\n\x1a\n', b'plain text', b'RIFF....AVI '):
            with self.subTest(data=data):
                self.assert_error(await self.send(data), 400, 'invalid_audio')
        self.assert_error(await self.client.post(GUEST + ASR, json={}, headers=self.headers), 400, 'invalid_audio')
        response = await self.client.post(GUEST + ASR, headers=self.headers,
                                          files=[('audio', ('a', WEBM)), ('audio', ('b', WEBM))])
        self.assert_error(response, 400, 'invalid_audio')
        response = await self.client.post(GUEST + ASR, headers=self.headers, files={'data': ('a', WEBM)})
        self.assert_error(response, 400, 'invalid_audio')
        self.assert_error(await self.send(headers={}), 400, 'invalid_guest_id')
        self.assertEqual((await self.quota())['asr_remaining'], 10)
        self.create.assert_not_called()

    async def test_magic_formats_size_boundary_and_no_temp_file(self):
        formats = [
            (WEBM + b'\x00' * (settings.ASR_MAX_BYTES - len(WEBM)), 'webm', 'webm'),
            (b'\0\0\0\x18ftypM4A ', 'm4a', 'mp4'),
            (b'OggS\0', 'ogg', 'ogg'),
            (b'RIFF\0\0\0\0WAVE', 'wav', 'wav'),
            (b'ID3\x04\x00', 'mp3', 'mpeg'),
            *((b'\xff' + bytes([header]) + b'\x90\x64', 'mp3', 'mpeg') for header in (0xfb, 0xf3, 0xf2)),
        ]
        with patch('starlette.formparsers.SpooledTemporaryFile', side_effect=AssertionError), \
                patch('tempfile.TemporaryFile', side_effect=AssertionError):
            for data, ext, mime in formats:
                with self.subTest(ext=ext):
                    response = await self.send(data)
                    self.assertEqual(response.json(), {'text': '请介绍青花瓷。', 'provider': 'backend'})
                    self.create.assert_awaited_with(model='test-asr',
                                                    file=(f'recording.{ext}', data, f'audio/{mime}'),
                                                    language='zh')
        self.assertEqual(response.headers['X-Guest-ASR-Remaining'], str(10 - len(formats)))
        self.openai.assert_called_with(api_key='test-key', base_url='https://upstream.example/v1',
                                      timeout=settings.ASR_TIMEOUT, max_retries=0)

    async def test_authenticated_endpoint(self):
        self.assertEqual((await self.send(url=BASE + ASR, headers={})).status_code, 401)
        with patch.dict(app.dependency_overrides, {get_current_user: lambda: TokenData(user_id=1)}):
            with patch.object(settings, 'ASR_MODEL', ''):
                self.assert_error(await self.send(url=BASE + ASR, headers={}), 503, 'asr_unconfigured')
            result = await self.send(url=BASE + ASR, headers={})
            self.assertEqual(result.json(), {'text': '请介绍青花瓷。', 'provider': 'backend'})
        self.assertEqual((await self.quota())['asr_remaining'], 10)

    async def test_upstream_errors_are_redacted_and_refunded(self):
        req = Request('POST', 'https://upstream.example/transcriptions')
        cases = [
            (APITimeoutError(req), 504, 'asr_timeout'),
            (asyncio.TimeoutError('private'), 504, 'asr_timeout'),
            (RateLimitError('private', response=Response(429, request=req), body=None), 429, 'asr_rate_limited'),
            (InternalServerError('private', response=Response(500, request=req), body=None), 502, 'asr_error'),
        ]
        for failure, status, code in cases:
            with self.subTest(code=code):
                self.create.side_effect = failure
                response = await self.send()
                self.assert_error(response, status, code)
                self.assertNotIn('private', response.text)
                self.assertEqual(response.headers['X-Guest-ASR-Remaining'], '10')
                self.assertEqual((await self.quota())['asr_remaining'], 10)

    async def test_independent_guest_quota_ip_precheck_and_chat_lock(self):
        self.assertIsNone((await self.limiter.reserve(self.id, '127.0.0.1'))[0])
        for expected in range(9, -1, -1):
            response = await self.send()
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers['X-Guest-ASR-Limit'], '10')
            self.assertEqual(response.headers['X-Guest-ASR-Remaining'], str(expected))
        self.assert_error(await self.send(b'not audio'), 429, 'guest_asr_quota_exceeded')
        quota = await self.quota()
        self.assertTrue(quota['asr_enabled'])
        self.assertEqual((quota['asr_limit'], quota['asr_remaining'], quota['remaining']), (10, 0, 10))
        self.assertIn(self.id, self.limiter.active)
        self.limiter.asr_ip_limit = 10
        self.assert_error(await self.send(headers={'X-Guest-Id': str(uuid4())}),
                          429, 'guest_asr_quota_exceeded')
        self.assertEqual(self.create.await_count, 10)

    async def test_atomic_charge_and_shanghai_day_rollover(self):
        limiter = GuestLimiter(10, 50, asr_limit=2, asr_ip_limit=1)
        self.assertTrue((await limiter.check_asr('a', 'ip'))[0])
        self.assertTrue((await limiter.check_asr('b', 'ip'))[0])
        a, b = await asyncio.gather(limiter.charge_asr('a', 'ip'), limiter.charge_asr('b', 'ip'))
        self.assertEqual(sum(result[0] is not None for result in (a, b)), 1)
        day = a[0] or b[0]
        with patch('services.guest.limiter.datetime') as clock:
            clock.now.return_value.date.return_value = day.replace(day=1) if day.day != 1 else day.replace(day=2)
            self.assertTrue((await limiter.check_asr('c', 'ip'))[0])
            await limiter.charge_asr('c', 'ip')
            await limiter.refund_asr('a' if a[0] else 'b', 'ip', charged_day=day)
            self.assertFalse((await limiter.check_asr('a', 'ip'))[0])
