import asyncio
import io
import logging
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from pypdf import PdfReader

from app.ai.tools.vision import IMAGE_EXTENSIONS, describe_image_bytes, user_upload_dir
from app.core import config
from app.core.deps import CurrentUser
from app.core.ratelimit import limit_upload
from app.db.vector_store import add_to_memory, warm_up

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1", tags=["Upload"])

IMAGE_MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
# Bounds the parsing work one upload can cause
MAX_PDF_PAGES = 300


def _extract_pdf(data: bytes) -> str:
    # pypdf: PyPDF2 is unmaintained and has a known infinite-loop bug on crafted files
    reader = PdfReader(io.BytesIO(data))
    if len(reader.pages) > MAX_PDF_PAGES:
        raise ValueError(f"PDF has more than {MAX_PDF_PAGES} pages")
    # extract_text() can return an empty string for image-only pages
    return "\n".join((page.extract_text() or "") for page in reader.pages)


def _save_image(user_id: str, ext: str, data: bytes) -> str:
    folder = user_upload_dir(user_id)
    folder.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid.uuid4().hex}{ext}"
    (folder / stored_name).write_bytes(data)
    return stored_name


async def _read_limited(file: UploadFile) -> bytes:
    limit = config.MAX_UPLOAD_MB * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status_code=413, detail=f"File is larger than {config.MAX_UPLOAD_MB} MB.")
    return data


@router.post("/upload")
async def upload_file(file: UploadFile = File(...), user: CurrentUser = Depends(limit_upload)):
    """Parses a PDF or image and stores its content in the caller's long-term memory."""
    name = file.filename or "upload"
    ext = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext != ".pdf" and ext not in IMAGE_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Only PDF and Image files (PNG, JPG, WEBP) are supported.")

    data = await _read_limited(file)
    stored_name = None
    # The memory store (and its embedding model, seconds on first use) loads while the file is read
    warm = asyncio.ensure_future(run_in_threadpool(warm_up))
    try:
        if ext == ".pdf":
            text = await run_in_threadpool(_extract_pdf, data)
        else:
            text = await run_in_threadpool(
                describe_image_bytes, data, IMAGE_MIME[ext],
                "Extract and summarize the text and visual content of this image.",
            )
    except Exception as e:
        logger.exception("Upload parsing failed")
        raise HTTPException(status_code=422, detail=f"Could not read the file: {e}") from e

    if not (text or "").strip():
        raise HTTPException(status_code=400, detail="No readable text/content found in the file.")

    if ext != ".pdf":
        # Saved only after it was read successfully: a failed upload leaves no file behind
        # for the vision agent to list. Disk I/O runs off the event loop.
        stored_name = await run_in_threadpool(_save_image, user.id, ext, data)

    metadata = {"source": name}
    if stored_name:
        metadata["stored_file"] = stored_name
    await warm  # never raises: a store failure is reported by add_to_memory below
    try:
        chunks = await run_in_threadpool(add_to_memory, text, user.id, metadata)
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"File was read but could not be saved to memory: {e}") from e

    return {
        "status": "success",
        "message": f"File '{name}' processed and saved to memory!",
        "content_length": len(text),
        "chunks": chunks,
        "stored_file": stored_name,
    }
