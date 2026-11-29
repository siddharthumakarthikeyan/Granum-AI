"""The desktop distribution verifies upstream bytes before extracting executable files."""
import hashlib
import importlib.util
import json
import stat
import zipfile
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location("desktop_runtime", Path(__file__).parents[1] / "tools/desktop_runtime.py")
runtime = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runtime)


@pytest.mark.parametrize("member", ["../outside", "/outside", "a/../../outside", "C:/outside", "a\\outside"])
def test_runtime_archive_rejects_escaping_paths(tmp_path, member):
    archive = tmp_path / "runtime.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr(member, "untrusted")
    with pytest.raises(ValueError, match="Unsafe"):
        runtime.unpack(archive, tmp_path / "staged")
    assert not (tmp_path / "staged").exists()


def test_runtime_archive_rejects_symlinks(tmp_path):
    archive = tmp_path / "runtime.zip"
    info = zipfile.ZipInfo("symlink")
    info.external_attr = (stat.S_IFLNK | 0o777) << 16
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr(info, "../outside")
    with pytest.raises(ValueError, match="Unsafe"):
        runtime.unpack(archive, tmp_path / "staged")


@pytest.mark.parametrize("in_checkout", [False, True])
def test_offline_staging_checks_bytes_and_preserves_the_original_archive(tmp_path, monkeypatch, in_checkout):
    root = tmp_path / "repo"
    shell = root / "desktop"
    shell.mkdir(parents=True)
    (shell / "package.json").write_text(json.dumps({"devDependencies": {"electron": "45.0.0"}}))
    (shell / "main.cjs").write_text("require('electron')")
    monkeypatch.setattr(runtime, "ROOT", root)
    cache = tmp_path / "cache"
    cache.mkdir()
    archive = cache / "electron-v45.0.0-linux-x64.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        executable = zipfile.ZipInfo("electron")
        executable.external_attr = (stat.S_IFREG | 0o755) << 16
        bundle.writestr(executable, b"example executable bytes")
        bundle.writestr("resources/default_app.asar", b"upstream placeholder")
    sha = hashlib.sha256(archive.read_bytes()).hexdigest()
    sums = cache / "electron-v45.0.0-SHASUMS256.txt"
    sums.write_text(f"{sha}  {archive.name}\n")
    output = shell / ".runtime" if in_checkout else tmp_path / "Granum"
    report = runtime.stage(output, "linux", cache, offline=True)
    assert report["archive_sha256"] == sha
    assert (output / "granum").read_bytes() == b"example executable bytes"
    assert (output / "resources/app/main.cjs").is_file()
    assert not (output / "resources/default_app.asar").exists()
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == sha
    sums.write_text(f"{'a' * 64}  {archive.name}\n")
    with pytest.raises(ValueError, match="checksum mismatch"):
        runtime.stage(tmp_path / "rejected", "linux", cache, offline=True)
    assert not (tmp_path / "rejected").exists()


def test_checksums_reject_missing_and_ambiguous_entries():
    with pytest.raises(ValueError, match="exactly one"):
        runtime.checksum("", "runtime.zip")
    line = f"{'a' * 64}  runtime.zip\n"
    with pytest.raises(ValueError, match="exactly one"):
        runtime.checksum(line * 2, "runtime.zip")
