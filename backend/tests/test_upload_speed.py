"""Faster image uploads: images shrunk before the vision call, a vision call that gives up quickly, the memory
store warmed while the file is read, and the embedding model kept outside the system temp folder."""
from __future__ import annotations

import io

import pytest
from PIL import Image, UnidentifiedImageError

from app.ai.tools import vision
from app.ai.tools.vision import MAX_IMAGE_SIDE, shrink_image


def _image(size, mode="RGB", fmt="JPEG", **save) -> bytes:
    out = io.BytesIO()
    Image.new(mode, size, (200, 30, 30, 128) if mode == "RGBA" else (200, 30, 30)).save(out, format=fmt, **save)
    return out.getvalue()


def _open(data: bytes) -> Image.Image:
    return Image.open(io.BytesIO(data))


def test_a_large_image_is_scaled_to_the_side_limit_keeping_its_shape():
    data, mime = shrink_image(_image((4000, 3000)), "image/jpeg")
    assert mime == "image/jpeg" and _open(data).size == (MAX_IMAGE_SIDE, MAX_IMAGE_SIDE * 3 // 4)


def test_a_small_image_is_sent_unchanged():
    original = _image((800, 600))
    assert shrink_image(original, "image/jpeg") == (original, "image/jpeg")


def test_a_transparent_image_stays_png():
    data, mime = shrink_image(_image((3000, 1000), mode="RGBA", fmt="PNG"), "image/png")
    assert mime == "image/png" and _open(data).mode == "RGBA" and max(_open(data).size) == MAX_IMAGE_SIDE


def test_a_phone_photo_is_turned_upright_from_its_exif_orientation():
    exif = Image.Exif()
    exif[0x0112] = 6  # "rotate 90° clockwise to display"
    data, _ = shrink_image(_image((4000, 3000), exif=exif.tobytes()), "image/jpeg")
    width, height = _open(data).size
    assert height > width


def test_an_unreadable_image_raises():
    with pytest.raises(UnidentifiedImageError):  # the upload turns it into a 422 "Could not read the file"
        shrink_image(b"\x89PNG not really", "image/png")


def test_the_vision_model_gets_the_shrunk_image(monkeypatch):
    sent = []

    class Model:
        def invoke(self, messages):
            sent.append(messages[0]["content"][1]["image_url"]["url"])
            return type("Reply", (), {"content": "a red square"})()

    monkeypatch.setattr("app.ai.llm.get_vision_llm", lambda: Model())
    big = _image((5000, 5000))
    assert vision.describe_image_bytes(big, "image/jpeg", "what is it?") == "a red square"
    assert sent[0].startswith("data:image/jpeg;base64,") and len(sent[0]) < len(big)


def test_the_vision_model_gives_up_quickly(monkeypatch):
    from app.ai import llm
    monkeypatch.setattr(llm.config, "GROQ_API_KEY", "gsk_test")
    model = llm.get_vision_llm()
    assert model.max_retries == llm.VISION_MAX_RETRIES <= 2 and model.request_timeout == llm.VISION_TIMEOUT_S


def test_the_embedding_model_is_kept_in_the_configured_folder(monkeypatch, tmp_path):
    from app.core import config
    from app.db import vector_store
    made = []
    monkeypatch.setattr("langchain_community.embeddings.FastEmbedEmbeddings", lambda **kw: made.append(kw))
    monkeypatch.setattr(config, "EMBEDDING_CACHE_DIR", str(tmp_path / "models"))
    vector_store._embeddings()
    assert made == [{"model_name": vector_store.EMBEDDING_MODEL, "cache_dir": str(tmp_path / "models")}]


def test_warm_up_never_raises():
    from app.db import vector_store
    vector_store.warm_up()  # the test embedding model refuses to load: the later write reports it, not the warm-up


def test_upload_warms_the_memory_store_while_reading_the_image(client, make_user, monkeypatch):
    calls = []
    monkeypatch.setattr("app.routers.upload.warm_up", lambda: calls.append("warm"))
    monkeypatch.setattr("app.routers.upload.describe_image_bytes", lambda *a: calls.append("read") or "A red square")
    monkeypatch.setattr("app.routers.upload.add_to_memory", lambda text, uid, meta: calls.append("save") or 1)
    user = make_user()
    res = client.post("/api/v1/upload", files={"file": ("r.png", b"\x89PNG", "image/png")}, headers=user["headers"])
    assert res.status_code == 200, res.text
    assert sorted(calls[:2]) == ["read", "warm"] and calls[2] == "save"  # warm + read both before the save
