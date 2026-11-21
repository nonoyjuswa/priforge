#!/usr/bin/env python3
"""Compare the PUBLIC folder's YOLO .txt labels with its COCO annotation file.

Usage (Windows):  py compare_public.py "C:\\path\\to\\Splitting\\PUBLIC"

Expects  images/ , labels/ , data.yaml  and  _annotations.coco*  in that folder.
It answers: do the COCO file and the .txt labels describe the same images, and
do they agree on what is in them? Read-only; nothing is changed.
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def read_names(folder):
    """{class_id: class_name} from data.yaml (dict form or list form)."""
    text = (folder / "data.yaml").read_text(encoding="utf-8", errors="ignore")
    try:
        import yaml
        names = yaml.safe_load(text).get("names")
        if isinstance(names, dict):
            return {int(k): str(v).strip() for k, v in names.items()}
        if isinstance(names, list):
            return {i: str(v).strip() for i, v in enumerate(names)}
    except ImportError:
        pass
    inline = re.search(r"^names:\s*\[(.*?)\]", text, re.M | re.S)
    if inline:
        items = [s.strip().strip("'\"") for s in inline.group(1).split(",") if s.strip()]
        return dict(enumerate(items))
    block = re.search(r"^names:\s*\n((?:[ \t]+\d+\s*:.*\n?)+)", text, re.M)
    out = {}
    if block:
        for line in block.group(1).splitlines():
            m = re.match(r"\s*(\d+)\s*:\s*(.+?)\s*$", line)
            if m:
                out[int(m.group(1))] = m.group(2).strip("'\"")
    return out


def base(stem):
    """Roboflow augmentation names look like  name_jpg.rf.<hash>; copies share what is before '.rf.'."""
    return stem.split(".rf.")[0]


def show(title, counter, classes):
    print(f"\n{title}")
    print(f"  {'class':<16}{'boxes':>12}")
    for c in classes:
        print(f"  {c:<16}{counter.get(c, 0):>12,}")


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    root = Path(sys.argv[1])
    coco_files = sorted(root.glob("_annotations.coco*"))
    if not coco_files:
        print("No _annotations.coco* file found in", root)
        sys.exit(1)

    # ---- COCO side: stem -> Counter(class -> boxes)
    d = json.load(open(coco_files[0], encoding="utf-8"))
    cats = {c["id"]: c["name"] for c in d["categories"]}
    id_stem = {i["id"]: Path(i["file_name"]).stem for i in d["images"]}
    coco = {s: Counter() for s in id_stem.values()}
    for a in d["annotations"]:
        coco[id_stem[a["image_id"]]][cats[a["category_id"]]] += 1

    # ---- Folder side: stem -> Counter(class -> boxes) from the .txt labels
    names = read_names(root)
    labels = {p.stem: p for p in (root / "labels").rglob("*.txt")}
    folder = {}
    for p in (root / "images").rglob("*"):
        if p.suffix.lower() not in IMG_EXT:
            continue
        cnt = Counter()
        lab = labels.get(p.stem)
        if lab is not None:
            for line in lab.read_text(encoding="utf-8", errors="ignore").splitlines():
                parts = line.split()
                if parts:
                    cnt[names.get(int(float(parts[0])), f"UNKNOWN_{parts[0]}")] += 1
        folder[p.stem] = cnt

    classes = sorted({c for cn in coco.values() for c in cn} | {c for cn in folder.values() for c in cn})

    print(f"COCO file: {coco_files[0].name} | images: {len(coco):,} | boxes: {sum(sum(c.values()) for c in coco.values()):,}")
    print(f"Folder   : images: {len(folder):,} | boxes: {sum(sum(c.values()) for c in folder.values()):,}")
    print("\nSample COCO names  :", sorted(coco)[:5])
    print("Sample folder names:", sorted(folder)[:5])

    # ---- Do the two sides cover the same images?
    exact = set(coco) & set(folder)
    print(f"\n=== Same images? ===")
    print(f"Folder images whose name is also in the COCO file : {len(exact):,} of {len(folder):,}")
    print(f"COCO images missing from the folder               : {len(set(coco) - set(folder)):,} of {len(coco):,}")

    fold_base = Counter(base(s) for s in folder)
    coco_base = {base(s) for s in coco}
    in_coco_base = sum(n for b, n in fold_base.items() if b in coco_base)
    print(f"\n=== Augmented copies? (names sharing the text before '.rf.') ===")
    print(f"Unique base names in folder: {len(fold_base):,} (for {len(folder):,} images)")
    print("Images per base name (copies : how many base names):",
          dict(sorted(Counter(fold_base.values()).items())))
    print(f"Folder images whose base name is in the COCO file: {in_coco_base:,} of {len(folder):,}")

    # ---- Do they agree on content for matching images?
    same = sum(1 for s in exact if coco[s] == folder[s])
    print(f"\n=== Same content? (images present on both sides) ===")
    print(f"Images where per-class box counts are identical: {same:,} of {len(exact):,}")
    tot_c, tot_f = Counter(), Counter()
    for s in exact:
        tot_c.update(coco[s])
        tot_f.update(folder[s])
    print(f"\n  {'class':<16}{'COCO boxes':>12}{'.txt boxes':>12}   (matching images only)")
    for c in classes:
        print(f"  {c:<16}{tot_c.get(c, 0):>12,}{tot_f.get(c, 0):>12,}")

    # ---- What do the folder-only images look like?
    only = Counter()
    for s, cnt in folder.items():
        if s not in coco:
            only.update(cnt)
    n_only = sum(1 for s in folder if s not in coco)
    print(f"\n=== Folder images NOT in the COCO file: {n_only:,} ===")
    show("Boxes in those images (from the .txt labels)", only, classes)


if __name__ == "__main__":
    main()