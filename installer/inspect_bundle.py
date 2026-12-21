"""Inspect the built artifacts without executing Windows binaries."""
import hashlib
import json
from pathlib import Path

import pefile
from PyInstaller.archive.readers import CArchiveReader

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "dist" / "LFS"
SETUP = ROOT / "release" / "LFS-Setup-1.0.0.exe"


def inspect():
    for name in ("LFS.exe", "LFS-cli.exe"):
        path = BUNDLE / name
        with pefile.PE(str(path), fast_load=True) as pe:
            assert pe.FILE_HEADER.Machine == 0x8664, name
        archive = CArchiveReader(str(path))
        pyz = next(n for n in archive.toc if n.endswith(".pyz"))
        modules = archive.open_embedded_archive(pyz).toc
        required = {"runtime", "batch_queue", "secure_backup", "document_policy", "local_ollama"}
        if name == "LFS.exe": required.update({"gui_batch", "gui_tools"})
        assert required.issubset(modules), (name, required - modules.keys())
        print(name, "x64 / modules OK")
    internal = BUNDLE / "_internal"
    for name in ("default_config.json", "PySide6/plugins/platforms/qwindows.dll",
                 "PySide6/QtWidgets.pyd", "python312.dll"):
        assert (internal / name).is_file(), name
    config = json.loads((internal / "default_config.json").read_text(encoding="utf-8"))
    assert config["cache_dir"] == "data/text_cache"
    assert config["ollama_endpoint"] == "http://127.0.0.1:11434"
    assert not any(p.name in {"aisorter.db", "gui_settings.json"} for p in BUNDLE.rglob("*"))
    with pefile.PE(str(SETUP), fast_load=True) as pe:
        assert pe.FILE_HEADER.Machine in (0x14c, 0x8664)
    with SETUP.open("rb") as stream:
        checksum = hashlib.file_digest(stream, "sha256").hexdigest()
    (SETUP.parent / "SHA256SUMS.txt").write_text(f"{checksum}  {SETUP.name}\n", encoding="ascii")
    print("Runtime files, clean configuration, setup PE and SHA256 OK")


if __name__ == "__main__":
    inspect()
