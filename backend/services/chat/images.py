"""Bound multipart data before Starlette can spool a guest photo to disk."""
import asyncio
from io import BytesIO
import json
from pathlib import Path
import re
from uuid import uuid4

from multipart.exceptions import MultipartParseError
from PIL import Image, ImageOps
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from config.config_info import settings
from core.llm.vision import DEFAULT_QUESTION
from services.agent import RunError

MAX_BYTES = 5 * 1024 * 1024
Image.MAX_IMAGE_PIXELS = 25_000_000


class PhotoForm(MultiPartParser):
    spool_max_size = MAX_BYTES
    image_size = 0
    complete = False

    def on_part_data(self, data, start, end):
        if self._current_part.file is not None:
            self.image_size += end - start
            if self.image_size > MAX_BYTES:
                raise MultiPartException('image_too_large')
        super().on_part_data(data, start, end)

    def on_end(self):
        self.complete = True


async def stream_payload(request, schema):
    photo = None
    try:
        if request.headers.get('content-type', '').lower().startswith('multipart/form-data'):
            parser = PhotoForm(request.headers, request.stream(), max_files=1, max_fields=1)
            form = await parser.parse()
            try:
                image = form.get('image')
                if not parser.complete or set(form) - {'payload', 'image'}:
                    raise ValueError
                if image is not None:
                    if not isinstance(image, UploadFile):
                        raise RunError(400, 'invalid_image')
                    photo = await image.read()
                data = json.loads(form['payload'])
                if photo is not None and isinstance(data, dict) and not str(data.get('content', '')).strip():
                    data['content'] = DEFAULT_QUESTION
            finally:
                await form.close()
        else:
            data = await request.json()
        return schema.model_validate(data), photo
    except MultiPartException as exc:
        if exc.message == 'image_too_large':
            raise RunError(413, 'image_too_large') from None
        raise RunError(422, 'invalid_request') from None
    except (ValueError, TypeError, KeyError, MultipartParseError):
        raise RunError(422, 'invalid_request') from None


def require_vision(mode):
    if mode != 5:
        raise RunError(422, 'vision_requires_smart_mode')
    if not settings.VLM_MODEL.strip():
        raise RunError(503, 'vision_unconfigured')


def _clean(raw):
    if len(raw) > MAX_BYTES:
        raise RunError(413, 'image_too_large')
    try:
        with Image.open(BytesIO(raw), formats=['JPEG', 'PNG', 'WEBP']) as source:
            if source.width * source.height > Image.MAX_IMAGE_PIXELS:
                raise ValueError
            pic = ImageOps.exif_transpose(source)
            pic.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
            if 'A' in pic.getbands() or 'transparency' in pic.info:
                rgba = pic.convert('RGBA')
                pic = Image.new('RGB', rgba.size, '#faf6ec')
                pic.paste(rgba, mask=rgba.getchannel('A'))
            else:
                pic = pic.convert('RGB')
            pic.info.clear()
            output = BytesIO()
            pic.save(output, format='JPEG', quality=85)
            jpeg = output.getvalue()
            return jpeg, dict(width=pic.width, height=pic.height, size=len(jpeg))
    except (OSError, SyntaxError, ValueError, OverflowError, Image.DecompressionBombError):
        raise RunError(400, 'invalid_image') from None


def _path(uid, image_id):
    if not re.fullmatch('[0-9a-f]{32}', image_id):
        raise RunError(404, 'not_found')
    root = Path(settings.CHAT_UPLOAD_DIR or Path(__file__).resolve().parents[2] / 'data' / 'chat_uploads')
    user_dir = root.resolve() / str(int(uid))
    path = user_dir / (image_id + '.jpg')
    if user_dir.resolve() != user_dir or not path.resolve().is_relative_to(user_dir) or path.is_symlink():
        raise RunError(404, 'not_found')
    return path


def _store(uid, jpeg, meta):
    image_id = uuid4().hex
    path = _path(uid, image_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.write_bytes(jpeg)
    except OSError:
        path.unlink(missing_ok=True)
        raise
    return dict(meta, id=image_id, url=f'/chat/images/{image_id}')


async def prepare_image(raw, uid=None):
    jpeg, meta = await asyncio.to_thread(_clean, raw)
    if uid is not None:
        meta = await asyncio.to_thread(_store, uid, jpeg, meta)
    return jpeg, meta


async def read_image(uid, image_id):
    def read():
        try:
            return _path(uid, image_id).read_bytes()
        except OSError:
            raise RunError(404, 'not_found') from None
    return await asyncio.to_thread(read)


async def delete_images(uid, image_ids):
    def remove():
        for image_id in image_ids:
            try:
                _path(uid, image_id).unlink(missing_ok=True)
            except (OSError, RunError):
                continue
    if image_ids:
        await asyncio.to_thread(remove)
