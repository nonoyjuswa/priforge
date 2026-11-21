"""Helpers shared by every Priforge command (one copy instead of one per script)."""
from __future__ import annotations

import sys
from pathlib import Path

IMAGE_EXTS = {'.jpg', '.jpeg', '.png', '.webp', '.bmp', '.tif', '.tiff'}
VIDEO_EXTS = {'.mp4', '.mov', '.avi', '.mkv', '.m4v', '.wmv', '.webm', '.mts', '.3gp'}
LABEL_EXT = '.txt'


def list_files(folder, exts, recursive=False):
    """Files in `folder` whose extension is in `exts`, sorted case-insensitively."""
    root = Path(folder)
    try:
        if not root.is_dir():
            return []
        it = root.rglob('*') if recursive else root.iterdir()
        return sorted((f for f in it if f.is_file() and f.suffix.lower() in exts),
                      key=lambda f: str(f).lower())
    except OSError:
        return []


def list_images(folder, recursive=False):
    return list_files(folder, IMAGE_EXTS, recursive)


def list_videos(path):
    """A single video file, or every video in a folder."""
    path = Path(path)
    if path.is_file():
        return [path]
    return list_files(path, VIDEO_EXTS)


def die(msg):
    """Print an error and stop (exit code 2 = bad input)."""
    print(f'\nERROR: {msg}\n', file=sys.stderr)
    sys.exit(2)