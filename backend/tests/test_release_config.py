"""Release configuration of the desktop shell (SPEC-P7.1): auto-update is signed, HTTPS-only and off in dev builds."""
from __future__ import annotations

import base64
import json
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TAURI = REPO / "apps" / "desktop" / "src-tauri"
# minisign / rsign private keys as `tauri signer generate` writes them (before and after base64)
PRIVATE_KEY_MARKERS = ("rsign encrypted secret key", "dW50cnVzdGVkIGNvbW1lbnQ6IHJzaWduIGVuY3J5cHRlZCBzZWNyZXQg")


def _json(name: str) -> dict:
    return json.loads((TAURI / name).read_text(encoding="utf-8"))


def test_updater_config_requires_signed_versions_over_https():
    conf = _json("tauri.updater.conf.json")
    updater = conf["plugins"]["updater"]
    assert conf["bundle"]["createUpdaterArtifacts"] is True
    assert updater["requireSignedVersion"] is True
    assert updater["endpoints"] and all(url.startswith("https://") for url in updater["endpoints"])
    assert updater["windows"]["installMode"] == "passive"
    assert not any(key.startswith("dangerous") for key in updater)
    key = base64.b64decode(updater["pubkey"], validate=True).decode()
    assert key.startswith("untrusted comment: minisign public key")  # the public half; never the secret one


def test_dev_builds_cannot_update():
    conf = _json("tauri.conf.json")
    assert "updater" not in conf.get("plugins", {})
    assert "createUpdaterArtifacts" not in conf["bundle"]


def test_the_web_view_gets_no_updater_permission():
    capability = _json("capabilities/default.json")
    assert not any(str(p).startswith("updater:") for p in capability["permissions"])


def test_no_signing_private_key_is_committed():
    tracked = subprocess.run(["git", "ls-files", "apps"], cwd=REPO, capture_output=True, text=True, check=True)
    for name in tracked.stdout.splitlines():
        path = REPO / name
        if path.suffix.lower() in {".png", ".ico", ".icns", ".woff2", ".lock"} or not path.is_file():
            continue
        if path.stat().st_size > 1_000_000:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        assert not any(marker in text for marker in PRIVATE_KEY_MARKERS), f"{name} looks like a signing private key"
