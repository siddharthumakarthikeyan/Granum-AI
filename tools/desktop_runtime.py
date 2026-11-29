"""Stage the pinned Electron runtime and Granum shell for development or packaging.

Downloads only from the upstream Electron release, verifies its published SHA-256,
and rejects unsafe archive members. No system settings are changed by this tool.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import runpy
import shutil
import stat
import tempfile
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]


def checksum(text: str, filename: str) -> str:
    matches = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("*") == filename and re.fullmatch(r"[a-fA-F0-9]{64}", parts[0]):
            matches.append(parts[0].lower())
    if len(matches) != 1:
        raise ValueError(f"Expected exactly one published checksum for {filename}")
    return matches[0]


def unpack(archive: Path, destination: Path) -> None:
    with zipfile.ZipFile(archive) as bundle:
        seen = set()
        for info in bundle.infolist():
            name = PurePosixPath(info.filename)
            mode = info.external_attr >> 16
            if (not name.parts or name.is_absolute() or ".." in name.parts or "\\" in info.filename or ":" in info.filename
                    or stat.S_ISLNK(mode) or name.as_posix().casefold() in seen):
                raise ValueError(f"Unsafe or duplicate runtime archive member: {info.filename}")
            seen.add(name.as_posix().casefold())
        for info in bundle.infolist():
            target = destination.joinpath(*PurePosixPath(info.filename).parts)
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with bundle.open(info) as source, target.open("wb") as output:
                shutil.copyfileobj(source, output)
            # Keep executable bits; installers own system permissions, not extraction.
            target.chmod((info.external_attr >> 16 & 0o777) or 0o644)


def download(url: str, destination: Path) -> None:
    temporary = destination.with_suffix(destination.suffix + ".partial")
    try:
        with urllib.request.urlopen(url, timeout=90) as response, temporary.open("wb") as output:
            shutil.copyfileobj(response, output)
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)


def stage(destination: Path, platform: str, cache: Path, *, offline: bool = False) -> dict:
    package = json.loads((ROOT / "desktop/package.json").read_text())
    version = package["devDependencies"]["electron"]
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("Pin Electron to an exact stable version before packaging")
    archive_name = f"electron-v{version}-{platform}-x64.zip"
    cache.mkdir(parents=True, exist_ok=True)
    archive, sums = cache / archive_name, cache / f"electron-v{version}-SHASUMS256.txt"
    base = f"https://github.com/electron/electron/releases/download/v{version}"
    if not offline:
        if not sums.exists():
            download(f"{base}/SHASUMS256.txt", sums)
        if not archive.exists():
            download(f"{base}/{archive_name}", archive)
    expected = checksum(sums.read_text(), archive_name)
    actual = _digest(archive)
    if actual != expected:
        raise ValueError(f"Electron archive checksum mismatch: {archive.name}; remove the cached archive and retry")
    if destination.exists():
        raise ValueError(f"Destination already exists: {destination}; choose an empty staging folder")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="granum-runtime-", dir=destination.parent) as temp:
        staging = Path(temp) / "app"
        staging.mkdir()
        unpack(archive, staging)
        binary = "electron.exe" if platform == "win32" else "electron"
        (staging / binary).rename(staging / ("Granum.exe" if platform == "win32" else "granum"))
        (staging / "resources/default_app.asar").unlink(missing_ok=True)
        def excluded(directory: str, names: list[str]) -> set[str]:
            # A source-checkout build stages beside desktop/.runtime. Never copy
            # that temporary staging tree back into its own resources/app.
            return {name for name in names if name in {"node_modules", ".runtime", "test", "package-lock.json"}
                    or (Path(directory) / name).resolve() == Path(temp).resolve()}

        shutil.copytree(ROOT / "desktop", staging / "resources/app", ignore=excluded)
        provenance = runpy.run_path(str(Path(__file__).resolve().parents[1] / "build_provenance.py"))
        report = {"electron": version, "archive": archive_name, "archive_sha256": actual, "platform": platform, "arch": "x64",
                  "shell_sha256": provenance["tree_hash"](staging / "resources/app")}
        (staging / "resources/desktop-runtime.json").write_text(json.dumps(report, indent=2) + "\n")
        staging.rename(destination)
    return report


def _digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--platform", choices=("linux", "win32"), default="win32" if os.name == "nt" else "linux")
    parser.add_argument("--cache", type=Path, default=ROOT / "build/cache")
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    print(json.dumps(stage(args.output.resolve(), args.platform, args.cache.resolve(), offline=args.offline), indent=2))
