"""Parse one bounded audio upload without creating a temporary file."""
from multipart.exceptions import MultipartParseError
from multipart.multipart import parse_options_header
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.requests import ClientDisconnect

from config.config_info import settings
from core.agent.contracts import AgentError
from core.llm.audio import asr_enabled, transcribe_audio
from services.agent import RunError

FORM_OVERHEAD = 16 * 1024
ERROR_STATUS = dict(asr_unconfigured=503, asr_timeout=504, asr_rate_limited=429, asr_error=502)


class AudioForm(MultiPartParser):
    def __init__(self, headers, stream, limit):
        super().__init__(headers, stream)
        self.limit = limit
        self.audio = bytearray()
        self.seen = False
        self.complete = False

    def on_headers_finished(self):
        disposition, options = parse_options_header(self._current_part.content_disposition)
        if (self.seen or disposition != b'form-data' or options.get(b'name') != b'audio'
                or b'filename' not in options):
            raise MultiPartException('invalid_audio')
        self.seen = True

    def on_part_data(self, data, start, end):
        if len(self.audio) + end - start > self.limit:
            raise MultiPartException('audio_too_large')
        self.audio.extend(memoryview(data)[start:end])

    def on_part_end(self):
        pass

    def on_end(self):
        self.complete = True


async def bounded_body(request, limit):
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit + FORM_OVERHEAD:
            raise MultiPartException('audio_too_large')
        yield chunk


def audio_format(data):
    if data.startswith(b'\x1a\x45\xdf\xa3'):
        return 'recording.webm', 'audio/webm'
    if data[4:8] == b'ftyp':
        return 'recording.m4a', 'audio/mp4'
    if data.startswith(b'OggS'):
        return 'recording.ogg', 'audio/ogg'
    if data.startswith(b'RIFF') and data[8:12] == b'WAVE':
        return 'recording.wav', 'audio/wav'
    if data.startswith((b'ID3', b'\xff\xfb', b'\xff\xf3', b'\xff\xf2')):
        return 'recording.mp3', 'audio/mpeg'
    raise RunError(400, 'invalid_audio')


async def read_audio(request):
    media_type, options = parse_options_header(request.headers.get('content-type', ''))
    if media_type != b'multipart/form-data' or not 0 < len(options.get(b'boundary', b'')) <= 70:
        raise RunError(400, 'invalid_audio')
    limit = settings.ASR_MAX_BYTES
    form = AudioForm(request.headers, bounded_body(request, limit), limit)
    try:
        await form.parse()
    except MultiPartException as exc:
        if exc.message == 'audio_too_large':
            raise RunError(413, 'audio_too_large') from None
        raise RunError(400, 'invalid_audio') from None
    except (MultipartParseError, ClientDisconnect):
        raise RunError(400, 'invalid_audio') from None
    if not form.complete:
        raise RunError(400, 'invalid_audio')
    filename, mime = audio_format(form.audio)
    return bytes(form.audio), filename, mime


def require_asr():
    if not asr_enabled():
        raise RunError(503, 'asr_unconfigured')


async def transcribe(audio):
    try:
        return dict(text=await transcribe_audio(*audio), provider='backend')
    except AgentError as exc:
        raise RunError(ERROR_STATUS[exc.code], exc.code) from None
