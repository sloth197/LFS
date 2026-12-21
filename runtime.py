"""Paths and child process commands for source and installed Windows builds."""
import json
import os
import sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))
SOURCE = Path(__file__).resolve().parent
INSTALL = Path(sys.executable).resolve().parent if FROZEN else SOURCE
RESOURCES = Path(sys._MEIPASS) if FROZEN else SOURCE
STATE = Path(os.environ["LOCALAPPDATA"]) / "LFS" if FROZEN else SOURCE


def initialize():
    if not FROZEN: return
    STATE.mkdir(parents=True, exist_ok=True)
    target = STATE / "config.json"
    if not target.exists():
        config = json.loads((RESOURCES / "default_config.json").read_text(encoding="utf-8"))
        config["cache_dir"] = str(STATE / "data" / "text_cache")
        try:
            with target.open("x", encoding="utf-8") as stream:
                json.dump(config, stream, ensure_ascii=False, indent=2)
        except FileExistsError:
            pass


def cli_command(args):
    if FROZEN: return [str(INSTALL / "LFS-cli.exe"), *map(str, args)]
    python = Path(sys.executable).with_name("python.exe")
    return [str(python if python.exists() else sys.executable), "-u", str(SOURCE / "main.py"), *map(str, args)]
