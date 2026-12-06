"""Extension release signing (SPEC-P3.2): ed25519 signatures over a canonical release statement + sha256 of the zip.

The core trusts only the public keys shipped with the app (`trusted_keys.json`), never keys from the registry. A
signature covers id, version, publisher and the file's sha256 together, so it cannot be replayed for another
extension, version or publisher. Signing shows who published a release, not that it is safe (FINAL_PLAN §5).
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import os
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from .manifest import SemVer, validate_extension_id

STATEMENT_FORMAT = 1
KEYS_FORMAT = 1
SHIPPED_KEYS = Path(__file__).with_name("trusted_keys.json")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_PUBLISHER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}$")
_CHUNK = 1 << 20


class SignatureError(ValueError):
    """A release or key that does not verify. Messages are user-safe: they never echo keys or signatures."""


@dataclass(frozen=True, slots=True)
class ReleaseStatement:
    """What a publisher signs: one exact file of one version of one extension."""

    id: str
    version: str
    publisher: str
    sha256: str

    def __post_init__(self) -> None:
        try:
            validate_extension_id(self.id)
            SemVer.parse(self.version)
        except ValueError as e:
            raise SignatureError(f"invalid release: {e}") from None
        if not _PUBLISHER.match(self.publisher):
            raise SignatureError("invalid release: publisher must be 1-64 letters, digits, spaces or . _ -")
        if not _SHA256.match(self.sha256):
            raise SignatureError("invalid release: sha256 must be 64 lowercase hex characters")

    def canonical(self) -> bytes:
        body = {"format": STATEMENT_FORMAT, "id": self.id, "version": self.version, "publisher": self.publisher,
                "sha256": self.sha256}
        return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


@dataclass(frozen=True, slots=True)
class VerifiedRelease:
    statement: ReleaseStatement
    archive: Path


class TrustedKeys:
    """Publisher name → ed25519 public keys. Several keys per publisher allow rotation."""

    def __init__(self, publishers: Mapping[str, Sequence[str]]) -> None:
        self._keys: dict[str, tuple[Ed25519PublicKey, ...]] = {}
        for publisher, encoded in publishers.items():
            if not isinstance(publisher, str) or not _PUBLISHER.match(publisher):
                raise SignatureError("trusted keys: invalid publisher name")
            if isinstance(encoded, str | bytes) or not isinstance(encoded, Sequence):
                raise SignatureError(f"trusted keys: {publisher} needs a list of keys")
            self._keys[publisher] = tuple(_public_key(k) for k in encoded)

    @classmethod
    def from_json(cls, text: str) -> TrustedKeys:
        try:
            data = json.loads(text)
        except ValueError:
            raise SignatureError("trusted keys: not valid JSON") from None
        if not isinstance(data, dict) or data.get("format") != KEYS_FORMAT or not isinstance(data.get("publishers"), dict):
            raise SignatureError(f"trusted keys: expected {{\"format\": {KEYS_FORMAT}, \"publishers\": {{...}}}}")
        return cls(data["publishers"])

    @classmethod
    def shipped(cls) -> TrustedKeys:
        return cls.from_json(SHIPPED_KEYS.read_text(encoding="utf-8"))

    def for_publisher(self, publisher: str) -> tuple[Ed25519PublicKey, ...]:
        return self._keys.get(publisher, ())

    def __len__(self) -> int:
        return sum(len(keys) for keys in self._keys.values())


def verify_statement(statement: ReleaseStatement, signature_b64: str, keys: TrustedKeys) -> None:
    candidates = keys.for_publisher(statement.publisher)
    if not candidates:
        raise SignatureError(f"no trusted key for publisher {statement.publisher!r}")
    signature = _b64(signature_b64, "signature")
    if len(signature) != 64:
        raise SignatureError("malformed signature")
    message = statement.canonical()
    for key in candidates:
        try:
            key.verify(signature, message)
            return
        except InvalidSignature:
            continue
    raise SignatureError(f"the signature does not match a trusted key of {statement.publisher!r}")


def verify_release(statement: ReleaseStatement, signature_b64: str, archive: str | os.PathLike[str],
                   keys: TrustedKeys) -> VerifiedRelease:
    """Signature first (cheap, and proves the expected hash came from the publisher), then the file's sha256."""
    verify_statement(statement, signature_b64, keys)
    path = Path(archive)
    if not hmac.compare_digest(sha256_file(path), statement.sha256):
        raise SignatureError("the downloaded file's checksum does not match the signed release")
    return VerifiedRelease(statement, path)


def sha256_file(path: str | os.PathLike[str]) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


# --- publisher tooling (`agentos ext-keygen`, `agentos ext-sign`) ----------------------------------------------------

def generate_keypair() -> tuple[bytes, str]:
    """(private key as unencrypted PKCS#8 PEM, public key as base64 of the raw 32 bytes)."""
    private = Ed25519PrivateKey.generate()
    pem = private.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption())
    return pem, public_key_b64(private)


def public_key_b64(private: Ed25519PrivateKey) -> str:
    raw = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return base64.b64encode(raw).decode("ascii")


def load_private_key(pem: bytes) -> Ed25519PrivateKey:
    try:
        key = serialization.load_pem_private_key(pem, password=None)
    except (ValueError, TypeError):
        raise SignatureError("not an unencrypted PEM private key") from None
    if not isinstance(key, Ed25519PrivateKey):
        raise SignatureError("the private key is not an ed25519 key")
    return key


def sign_statement(statement: ReleaseStatement, private_pem: bytes) -> str:
    return base64.b64encode(load_private_key(private_pem).sign(statement.canonical())).decode("ascii")


def write_private_key(path: str | os.PathLike[str], pem: bytes) -> None:
    """Creates the file (never overwrites) with user-only permissions where the OS supports them."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(pem)


def registry_fields(statement: ReleaseStatement, signature_b64: str) -> dict[str, Any]:
    """The signed fields of a registry `index.json` entry (P3.3 adds the download URL)."""
    return {"id": statement.id, "version": statement.version, "publisher": statement.publisher,
            "sha256": statement.sha256, "signature": signature_b64}


def _b64(text: str, what: str) -> bytes:
    if not isinstance(text, str):
        raise SignatureError(f"malformed {what}")
    try:
        return base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        raise SignatureError(f"malformed {what}") from None


def _public_key(text: Any) -> Ed25519PublicKey:
    raw = _b64(text, "public key")
    if len(raw) != 32:
        raise SignatureError("trusted keys: an ed25519 public key is 32 bytes")
    return Ed25519PublicKey.from_public_bytes(raw)
