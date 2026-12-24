# -*- mode: python ; coding: utf-8 -*-
# One folder with two programs. YTDownloader.exe is the window and leaves the extractors out;
# ytdl.exe is the terminal tool, and also the engine that the window starts (see service.py).
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules, copy_metadata

HERE = Path(SPECPATH)

# They are in the same environment because of other tools, or are optional and not used here.
UNUSED = ["av", "ctranslate2", "faster_whisper", "huggingface_hub", "matplotlib", "numpy",
          "onnxruntime", "rich", "scipy", "sympy", "tokenizers", "torch", "typer"]
EXTRACTORS = ["engine.core", "engine.sources", "engine.universal", "gallery_dl", "yt_dlp"]
# Picture formats that no file of the window has, and compression that it never uses.
WINDOW_UNUSED = ["PIL._avif", "PIL._imagingcms", "PIL._webp", "bz2", "lzma"]
# Time zones, translations and demos of Tcl.
TCL_UNUSED = ("_tcl_data/msgs/", "_tcl_data/tzdata/", "_tk_data/demos/", "_tk_data/msgs/")


def program(script, name, console, optimize=0, **options):
    """Analysis of a program and its executable; the libraries go to the folder."""
    found = Analysis([str(HERE / script)], pathex=[str(HERE.parent)], optimize=optimize, **options)
    found.datas = [one for one in found.datas
                   if not one[0].replace("\\", "/").startswith(TCL_UNUSED)]
    executable = EXE(PYZ(found.pure), found.scripts, exclude_binaries=True, name=name,
                     console=console, upx=False, icon=str(HERE / "assets/app.ico"))
    return executable, found.binaries, found.datas


window = program(
    "gui.py", "YTDownloader", console=False, optimize=2,
    datas=[(str(HERE / "assets"), "assets")],
    hiddenimports=["PIL._tkinter_finder"],
    excludes=UNUSED + EXTRACTORS + WINDOW_UNUSED)
engine = program(
    "cli.py", "ytdl", console=True,
    # The name of this folder tells the version to the window.
    datas=copy_metadata("yt-dlp"),
    # Loaded by name while running.
    hiddenimports=[module for package in ("gallery_dl", "mutagen", "yt_dlp", "yt_dlp_ejs")
                   for module in collect_submodules(package)],
    excludes=UNUSED + ["PIL", "tkinter"])

COLLECT(*window, *engine, name="YTDownloader", upx=False)
