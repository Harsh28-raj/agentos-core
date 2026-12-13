import base64
import io
import mimetypes
from pathlib import Path

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from app.core import config as app_config

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}


def user_upload_dir(user_id: str) -> Path:
    return (app_config.UPLOAD_DIR / str(user_id)).resolve()


MAX_IMAGE_SIDE = 1568           # px; vision models scale larger images down anyway, so the extra bytes only cost time
SHRINK_ABOVE_BYTES = 1_000_000   # smaller images within the side limit are sent as they are
JPEG_QUALITY = 85


def shrink_image(data: bytes, mime_type: str) -> tuple[bytes, str]:
    """The image scaled to at most `MAX_IMAGE_SIDE` and re-compressed (JPEG, or PNG when it has transparency),
    upright per its EXIF orientation. Small images come back unchanged. Raises on an unreadable image."""
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(data)) as opened:
        opened.load()
        if max(opened.size) <= MAX_IMAGE_SIDE and len(data) <= SHRINK_ABOVE_BYTES:
            return data, mime_type
        image = ImageOps.exif_transpose(opened)
    image.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):
        image.save(out, format="PNG", optimize=True)
        return out.getvalue(), "image/png"
    image.convert("RGB").save(out, format="JPEG", quality=JPEG_QUALITY, optimize=True)
    return out.getvalue(), "image/jpeg"


def describe_image_bytes(data: bytes, mime_type: str, prompt: str) -> str:
    """Sends an image, shrunk first, to the configured vision-capable Groq model."""
    from app.ai.llm import get_vision_llm

    data, mime_type = shrink_image(data, mime_type)
    encoded = base64.b64encode(data).decode("utf-8")
    msg = get_vision_llm().invoke([{
        "role": "user",
        "content": [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{encoded}"}},
        ],
    }])
    return msg.content


@tool
def analyze_image(
    file_name: str,
    prompt: str = "Extract and summarize the text and visual content of this image.",
    config: RunnableConfig = None,
) -> str:
    """Analyze an image the user uploaded earlier (text, diagrams, receipts, screenshots).

    Args:
        file_name: The stored file name returned by the upload (e.g. '3f2a...c1.png').
        prompt: What to look for in the image.
    """
    user_id = (config or {}).get("configurable", {}).get("user_id")
    if not user_id:
        return "Error: no authenticated user for this request."
    base = user_upload_dir(user_id)
    # Only bare names inside the caller's own upload folder: no paths, no traversal.
    path = (base / Path(file_name).name).resolve()
    if path.parent != base or path.suffix.lower() not in IMAGE_EXTENSIONS:
        return "Error: unknown image. Ask the user to upload the image first."
    if not path.exists():
        uploads = sorted(p.name for p in base.glob("*") if p.suffix.lower() in IMAGE_EXTENSIONS) if base.exists() else []
        return f"Error: image '{path.name}' not found. Uploaded images: {', '.join(uploads) or 'none'}."
    try:
        mime_type = mimetypes.guess_type(path.name)[0] or "image/jpeg"
        from app.ai.guardrails import untrusted
        # Text inside images can be written by anyone: hand it to the model as data
        return untrusted("image", describe_image_bytes(path.read_bytes(), mime_type, prompt))
    except Exception as e:
        return f"Error analyzing image: {e}"
