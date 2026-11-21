#!/usr/bin/env python3
"""Count boxes and images per class in a COCO annotation file.

Usage:  py scripts\\coco_check.py "D:\\Splitting\\PUBLIC\\_annotations.coco.json"
Read-only; nothing is changed.
"""
import json
import sys
from collections import Counter, defaultdict

if len(sys.argv) < 2:
    print(__doc__)
    sys.exit(1)

with open(sys.argv[1], encoding="utf-8") as f:
    d = json.load(f)
cats = {c["id"]: c["name"] for c in d["categories"]}
boxes, imgs = Counter(), defaultdict(set)
for a in d["annotations"]:
    n = cats[a["category_id"]]
    boxes[n] += 1
    imgs[n].add(a["image_id"])
print("images:", len(d["images"]), "| annotations:", len(d["annotations"]))
print(f"{'class':<16}{'boxes':>10}{'images':>12}")
for n in sorted(boxes):
    print(f"{n:<16}{boxes[n]:>10,}{len(imgs[n]):>12,}")