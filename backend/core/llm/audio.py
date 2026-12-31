"""Speech-to-text via an independently configurable OpenAI-compatible gateway."""
import asyncio

from openai import APITimeoutError, AsyncOpenAI, RateLimitError

from config.config_info import settings
from core.agent.contracts import AgentError


def asr_enabled():
    return bool(settings.ASR_MODEL.strip())


async def transcribe_audio(audio_bytes, filename, mime):
    if not asr_enabled():
        raise AgentError('asr_unconfigured')
    try:
        async with AsyncOpenAI(api_key=settings.ASR_API_KEY.strip() or settings.AIHUBMIX_API_KEY,
                               base_url=settings.ASR_BASE_URL.strip() or settings.AIHUBMIX_BASE_URL,
                               timeout=settings.ASR_TIMEOUT, max_retries=0) as client:
            result = await asyncio.wait_for(client.audio.transcriptions.create(
                model=settings.ASR_MODEL.strip(), file=(filename, audio_bytes, mime), language='zh',
            ), timeout=settings.ASR_TIMEOUT)
            return result.text.strip()
    except (APITimeoutError, asyncio.TimeoutError):
        raise AgentError('asr_timeout') from None
    except RateLimitError:
        raise AgentError('asr_rate_limited') from None
    except Exception:
        raise AgentError('asr_error') from None
