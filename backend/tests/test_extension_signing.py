"""Extension release signing (SPEC-P3.2)."""
from __future__ import annotations

import base64
import json
from dataclasses import replace
from pathlib import Path

import pytest

from app import cli
from app.core import brand
from app.extensions import signing
from app.extensions.signing import (
    ReleaseStatement,
    SignatureError,
    TrustedKeys,
    generate_keypair,
    sha256_file,
    sign_statement,
    verify_release,
    verify_statement,
)

HASH = "a" * 64


@pytest.fixture(scope="module")
def pair():
    return generate_keypair()


def statement(**changes) -> ReleaseStatement:
    base = ReleaseStatement("ai-usage", "1.2.0", "agentos", HASH)
    return replace(base, **changes) if changes else base


def keys_for(*publics: str, publisher: str = "agentos") -> TrustedKeys:
    return TrustedKeys({publisher: list(publics)})


def test_statement_bytes_are_canonical_and_stable():
    assert statement().canonical() == (
        b'{"format":1,"id":"ai-usage","publisher":"agentos","sha256":"' + HASH.encode() + b'","version":"1.2.0"}')


@pytest.mark.parametrize("changes", [{"id": "Bad Id"}, {"version": "1.2"}, {"sha256": "A" * 64},
                                     {"sha256": "abc"}, {"publisher": ""}, {"publisher": "x" * 65}])
def test_statement_fields_are_validated(changes):
    with pytest.raises(SignatureError):
        statement(**changes)


def test_round_trip_verifies(pair):
    pem, public = pair
    verify_statement(statement(), sign_statement(statement(), pem), keys_for(public))


@pytest.mark.parametrize("changes", [{"id": "health"}, {"version": "1.2.1"}, {"publisher": "someone"},
                                     {"sha256": "b" * 64}])
def test_a_signature_cannot_be_replayed_for_other_fields(pair, changes):
    pem, public = pair
    signature = sign_statement(statement(), pem)
    keys = TrustedKeys({"agentos": [public], "someone": [public]})
    with pytest.raises(SignatureError):
        verify_statement(statement(**changes), signature, keys)


def test_unknown_publisher_and_wrong_key_fail(pair):
    pem, _ = pair
    _, other_public = generate_keypair()
    signature = sign_statement(statement(), pem)
    with pytest.raises(SignatureError, match="no trusted key"):
        verify_statement(statement(), signature, keys_for(other_public, publisher="else"))
    with pytest.raises(SignatureError, match="does not match"):
        verify_statement(statement(), signature, keys_for(other_public))


def test_rotation_any_listed_key_verifies(pair):
    pem, public = pair
    _, old_public = generate_keypair()
    verify_statement(statement(), sign_statement(statement(), pem), keys_for(old_public, public))


@pytest.mark.parametrize("signature", ["", "not base64!", base64.b64encode(b"short").decode(), 42])
def test_malformed_signatures_fail_cleanly(pair, signature):
    with pytest.raises(SignatureError, match="malformed signature"):
        verify_statement(statement(), signature, keys_for(pair[1]))


def test_key_files_are_strict():
    with pytest.raises(SignatureError):
        TrustedKeys.from_json("nope")
    with pytest.raises(SignatureError):
        TrustedKeys.from_json('{"format": 2, "publishers": {}}')
    with pytest.raises(SignatureError):
        TrustedKeys.from_json('{"format": 1, "publishers": {"agentos": "one-key-not-a-list"}}')
    with pytest.raises(SignatureError, match="32 bytes"):
        TrustedKeys.from_json(json.dumps({"format": 1, "publishers": {"agentos": [base64.b64encode(b"x").decode()]}}))


def test_shipped_key_file_trusts_only_the_first_party_publisher():
    """A new publisher must be a deliberate change here too: its key lets releases install on every machine."""
    keys = TrustedKeys.shipped()
    assert len(keys) == 1
    shipped = json.loads((Path(signing.__file__).parent / "trusted_keys.json").read_text(encoding="utf-8"))
    assert list(shipped["publishers"]) == [brand.FIRST_PARTY_PUBLISHER]


def test_a_release_signed_with_another_key_is_refused_by_the_shipped_keys(pair):
    pem, _ = pair
    signed = statement(publisher=brand.FIRST_PARTY_PUBLISHER)
    with pytest.raises(SignatureError):
        verify_statement(signed, sign_statement(signed, pem), TrustedKeys.shipped())


def test_verify_release_checks_the_file(pair, tmp_path):
    pem, public = pair
    archive = tmp_path / "ai-usage-1.2.0.zip"
    archive.write_bytes(b"PK\x03\x04 release bytes")
    signed = statement(sha256=sha256_file(archive))
    signature = sign_statement(signed, pem)
    assert verify_release(signed, signature, archive, keys_for(public)).archive == archive
    archive.write_bytes(b"PK\x03\x04 tampered bytes")
    with pytest.raises(SignatureError, match="checksum"):
        verify_release(signed, signature, archive, keys_for(public))


def test_cli_creates_a_key_and_signs_a_verifiable_release(tmp_path, capsys):
    key = tmp_path / "publisher.pem"
    assert cli.main(["ext-keygen", str(key)]) == 0
    public = capsys.readouterr().out.strip().splitlines()[-1]
    assert cli.main(["ext-keygen", str(key)]) == 1  # never overwrites a key
    capsys.readouterr()
    archive = tmp_path / "search-1.0.0.zip"
    archive.write_bytes(b"PK zip")
    assert cli.main(["ext-sign", str(archive), "--key", str(key), "--id", "search", "--version", "1.0.0",
                     "--publisher", "agentos"]) == 0
    entry = json.loads(capsys.readouterr().out)
    signed = ReleaseStatement(entry["id"], entry["version"], entry["publisher"], entry["sha256"])
    verify_release(signed, entry["signature"], archive, keys_for(public))
    assert cli.main(["ext-sign", str(archive), "--key", str(archive), "--id", "search", "--version", "1.0.0",
                     "--publisher", "agentos"]) == 1  # not a key
