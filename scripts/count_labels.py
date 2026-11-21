#!/usr/bin/env python3
"""Priforge dataset counter.

Counts, for every source folder: images, boxes per class, and images that
contain each class. Classes are matched BY NAME (from each folder's data.yaml,
or classes.txt if there is no data.yaml), so sources that number their classes
differently are still counted correctly. It also warns when class IDs differ
between sources, because those labels must be remapped before merging.

Usage (Windows):   py count_labels.py "C:\\path\\to\\Splitting"
Usage (other):     python3 count_labels.py /path/to/Splitting

Every folder under the given root (at any depth) that contains both  images/
and  labels/  is treated as one source, so SYNTHETIC/1stOutput and
SYNTHETIC/2nd Output are counted separately and then combined. Sources are
grouped by the first word of their top-level folder name (PUBLIC, REAL,
SYNTHETIC) for the combined table. The sources found are listed at the start.
Two CSVs are written to the current folder:
  counts_summary.csv  - boxes per class and images containing each class
  images_summary.csv  - image counts, label-file counts and problem counts
The script only reads your files; it never changes them.
"""
import csv
import re
import sys
from collections import Counter
from pathlib import Path

IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def read_names(folder):
    """Class names from this folder, else from its parent (e.g. Dataset/data.yaml for Dataset/train)."""
    names = _read_names_here(folder)
    if not names and folder.parent != folder:
        names = _read_names_here(folder.parent)
    return names


def _read_names_here(folder):
    """Return {class_id: class_name} from data.yaml, else classes.txt."""
    yaml_path = folder / "data.yaml"
    if yaml_path.exists():
        text = yaml_path.read_text(encoding="utf-8", errors="ignore")
        try:
            import yaml  # PyYAML, if installed
            names = yaml.safe_load(text).get("names")
            if isinstance(names, dict):
                return {int(k): str(v).strip() for k, v in names.items()}
            if isinstance(names, list):
                return {i: str(v).strip() for i, v in enumerate(names)}
        except ImportError:
            pass
        # Fallback parser: "names:" followed by "  0: name" lines or "[a, b, c]"
        inline = re.search(r"^names:\s*\[(.*?)\]", text, re.M | re.S)
        if inline:
            items = [s.strip().strip("'\"") for s in inline.group(1).split(",") if s.strip()]
            return dict(enumerate(items))
        block = re.search(r"^names:\s*\n((?:[ \t]+\d+\s*:.*\n?)+)", text, re.M)
        if block:
            out = {}
            for line in block.group(1).splitlines():
                m = re.match(r"\s*(\d+)\s*:\s*(.+?)\s*$", line)
                if m:
                    out[int(m.group(1))] = m.group(2).strip("'\"")
            return out
    classes_path = folder / "classes.txt"
    if classes_path.exists():
        lines = classes_path.read_text(encoding="utf-8", errors="ignore").splitlines()
        return {i: s.strip() for i, s in enumerate(l for l in lines if l.strip())}
    return {}


def scan_source(folder):
    names = read_names(folder)
    images = {p.stem: p for p in (folder / "images").rglob("*") if p.suffix.lower() in IMG_EXT}
    labels = {p.stem: p for p in (folder / "labels").rglob("*.txt")}

    boxes, img_with = Counter(), Counter()
    no_label_file = empty_label = odd_lines = bad_lines = 0
    max_boxes = 0

    for stem in images:
        lab = labels.get(stem)
        if lab is None:
            no_label_file += 1
            continue
        seen = set()
        n = 0
        for line in lab.read_text(encoding="utf-8", errors="ignore").splitlines():
            parts = line.split()
            if not parts:
                continue
            try:
                cid = int(float(parts[0]))
            except ValueError:
                bad_lines += 1
                continue
            if len(parts) != 5:
                odd_lines += 1  # polygon/segmentation or malformed; still counted
            name = names.get(cid, f"UNKNOWN_ID_{cid}")
            boxes[name] += 1
            seen.add(name)
            n += 1
        if n == 0:
            empty_label += 1
        max_boxes = max(max_boxes, n)
        for name in seen:
            img_with[name] += 1

    return {
        "names": names, "n_images": len(images), "n_label_files": len(labels),
        "boxes": boxes, "img_with": img_with,
        "no_label_file": no_label_file, "empty_label": empty_label,
        "orphan_labels": len(set(labels) - set(images)),
        "odd_lines": odd_lines, "bad_lines": bad_lines, "max_boxes": max_boxes,
    }


def print_counts(title, n_images, boxes, img_with):
    print(f"\n=== {title} ===")
    print(f"{'class':<16}{'boxes':>10}{'images with class':>20}")
    for c in sorted(boxes):
        print(f"{c:<16}{boxes[c]:>10,}{img_with[c]:>20,}")
    total = sum(boxes.values())
    print(f"{'TOTAL':<16}{total:>10,}   ({n_images:,} images)")


def short(name):
    """Compact label for a source path, e.g. 'SYNTHETIC id, credit, docs 1000/1stOutput' -> 'SYNTHETIC/1stOutput'."""
    parts = name.split("/")
    first = parts[0].split()[0].strip(",")
    return first if len(parts) == 1 else f"{first}/{parts[-1]}"


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    root = Path(sys.argv[1])
    sources = sorted({p.parent for p in root.rglob("images")
                      if p.is_dir() and (p.parent / "labels").is_dir()})
    if not sources:
        print(f"No source folders (with images/ and labels/) found under {root}")
        sys.exit(1)
    print("Sources found:")
    for src in sources:
        print("  -", src.relative_to(root).as_posix())

    results, csv_rows, img_rows = {}, [], []
    for src in sources:
        name = src.relative_to(root).as_posix()
        r = scan_source(src)
        results[name] = r
        img_rows.append([name, r["n_images"], r["n_label_files"], r["no_label_file"],
                         r["empty_label"], r["orphan_labels"], r["odd_lines"]])
        print_counts(name, r["n_images"], r["boxes"], r["img_with"])
        print(f"  label files: {r['n_label_files']:,} | images with no label file: {r['no_label_file']:,} "
              f"| images with empty label file: {r['empty_label']:,} | labels without an image: {r['orphan_labels']:,}")
        print(f"  most boxes in one image: {r['max_boxes']} | lines not in 5-value box format: {r['odd_lines']} "
              f"| unreadable lines: {r['bad_lines']}")
        if not r["names"]:
            print("  WARNING: no data.yaml or classes.txt found; class names are unknown")
        for c in sorted(r["boxes"]):
            csv_rows.append([name, c, r["boxes"][c], r["img_with"][c]])

    # Combined by source group (first word of the folder name)
    groups = {}
    for name, r in results.items():
        g = name.split("/")[0].split()[0].strip(",").upper()
        agg = groups.setdefault(g, {"n_images": 0, "boxes": Counter(), "img_with": Counter()})
        agg["n_images"] += r["n_images"]
        agg["boxes"].update(r["boxes"])
        agg["img_with"].update(r["img_with"])
    for g, agg in groups.items():
        print_counts(f"{g} (all folders combined)", agg["n_images"], agg["boxes"], agg["img_with"])
        img_rows.append([f"{g} (combined)", agg["n_images"], "", "", "", "", ""])
        for c in sorted(agg["boxes"]):
            csv_rows.append([f"{g} (combined)", c, agg["boxes"][c], agg["img_with"][c]])

    # Class-ID consistency check across sources
    print("\n=== Class IDs by source ===")
    all_names = sorted({n for r in results.values() for n in r["names"].values()})
    ids = {n: {} for n in all_names}
    for sname, r in results.items():
        for cid, n in r["names"].items():
            ids[n][sname] = cid
    for n in all_names:
        print(f"{n:<16}" + "  ".join(f"{short(s)}: {cid}" for s, cid in ids[n].items()))
    if any(len(set(v.values())) > 1 for v in ids.values()):
        print("\nWARNING: the same class has different IDs in different sources.")
        print("Remap the label files to ONE shared class list before merging or training.")
    else:
        print("\nOK: class IDs agree across all sources.")

    with open("counts_summary.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["source", "class", "boxes", "images_with_class"])
        w.writerows(csv_rows)
    with open("images_summary.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["source", "images", "label_files", "images_no_label_file",
                    "images_empty_label", "labels_without_image", "lines_not_5_values"])
        w.writerows(img_rows)
    print("\nSaved counts_summary.csv and images_summary.csv in the current folder.")


if __name__ == "__main__":
    main()