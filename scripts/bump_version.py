"""Sets the desktop app's version everywhere it lives, so a release tag `v<version>` matches (docs/RELEASING.md).

    python scripts/bump_version.py            # show the current version in each file
    python scripts/bump_version.py 0.2.0      # set it in all of them

Files: apps/desktop/src-tauri/tauri.conf.json, apps/desktop/src-tauri/Cargo.toml, apps/desktop/src-tauri/Cargo.lock
(CI builds with `--locked`, so the lock must follow) and apps/desktop/package.json. Nothing is committed or tagged.
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DESKTOP = ROOT / "apps" / "desktop"
SEMVER = re.compile(r"^\d+\.\d+\.\d+(-[0-9A-Za-z.-]+)?$")


@dataclass(frozen=True)
class VersionSpot:
    """One file and the pattern whose group 2 is the version (groups 1 and 3 are kept as they are)."""

    path: Path
    pattern: re.Pattern[str]

    def read(self) -> str:
        match = self.pattern.search(self.path.read_text(encoding="utf-8"))
        if match is None:
            raise SystemExit(f"No version found in {self.path.relative_to(ROOT)}")
        return match.group(2)

    def write(self, version: str) -> None:
        text = self.path.read_text(encoding="utf-8")
        new_text, count = self.pattern.subn(lambda m: f"{m.group(1)}{version}{m.group(3)}", text, count=1)
        if count != 1:
            raise SystemExit(f"No version found in {self.path.relative_to(ROOT)}")
        self.path.write_bytes(new_text.encode("utf-8"))


SPOTS = (
    VersionSpot(DESKTOP / "src-tauri" / "tauri.conf.json", re.compile(r'("version":\s*")([^"]+)(")')),
    VersionSpot(DESKTOP / "src-tauri" / "Cargo.toml", re.compile(r'(?m)(^version\s*=\s*")([^"]+)(")')),
    VersionSpot(DESKTOP / "src-tauri" / "Cargo.lock", re.compile(r'(name = "desktop"\r?\nversion = ")([^"]+)(")')),
    VersionSpot(DESKTOP / "package.json", re.compile(r'("version":\s*")([^"]+)(")')),
)


def show() -> int:
    versions = {spot.path.relative_to(ROOT).as_posix(): spot.read() for spot in SPOTS}
    for path, version in versions.items():
        print(f"{version:>12}  {path}")
    if len(set(versions.values())) > 1:
        print("The versions differ: run `python scripts/bump_version.py <version>` to align them.")
        return 1
    return 0


def bump(version: str) -> int:
    if not SEMVER.match(version):
        print(f"Not a version like 1.2.3: {version!r} (no leading 'v')")
        return 2
    for spot in SPOTS:
        spot.write(version)
        print(f"set {version} in {spot.path.relative_to(ROOT).as_posix()}")
    print(f'\nNext: git commit -am "Release v{version}" && git tag v{version} && git push origin HEAD v{version}')
    return 0


def main(argv: list[str]) -> int:
    if len(argv) > 1 or (argv and argv[0] in {"-h", "--help"}):
        print(__doc__)
        return 0 if argv and argv[0] in {"-h", "--help"} else 2
    return bump(argv[0]) if argv else show()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
