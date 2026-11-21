#!/usr/bin/env python3
"""Profile image filenames to see how images should be grouped before splitting.

Usage (Windows):  py profile_names.py "C:\\path\\to\\Splitting"

For every source folder (any folder containing images/ and labels/, at any depth)
it groups filenames into PATTERNS: digits become '#', and the Roboflow
'.rf.<hash>' tail is removed. For each pattern it prints how many images use it
and three example names (first, middle, last in sorted order).

Why: images from the same video (or the same background / same mockup) are
near-duplicates and must stay in ONE split. Name patterns reveal where those
families are. Read-only; nothing is changed.
"""
import re
import sys
from collections import defaultdict
from pathlib import Path

IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
TOP = 15


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    root = Path(sys.argv[1])
    sources = sorted({p.parent for p in root.rglob("images")
                      if p.is_dir() and (p.parent / "labels").is_dir()})
    if not sources:
        print("No source folders (with images/ and labels/) found under", root)
        sys.exit(1)

    for src in sources:
        fam = defaultdict(list)
        for p in (src / "images").rglob("*"):
            if p.suffix.lower() in IMG_EXT:
                name = p.stem.split(".rf.")[0]
                fam[re.sub(r"\d+", "#", name)].append(name)
        total = sum(len(v) for v in fam.values())
        print(f"\n=== {src.relative_to(root).as_posix()}: {total:,} images, {len(fam):,} name patterns ===")
        ranked = sorted(fam.items(), key=lambda kv: -len(kv[1]))
        for pat, names in ranked[:TOP]:
            names.sort()
            ex = [names[0], names[len(names) // 2], names[-1]]
            print(f"  {len(names):>7,}  {pat}")
            print(f"           e.g. {ex}")
        if len(ranked) > TOP:
            rest = sum(len(v) for _, v in ranked[TOP:])
            print(f"  ... plus {len(ranked) - TOP:,} smaller patterns covering {rest:,} images")


if __name__ == "__main__":
    main()