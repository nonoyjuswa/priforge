#!/usr/bin/env python3
"""Priforge dataset preparation: remap classes -> group images -> split -> (optionally) write.

Usage (Windows):
  py prepare_split.py "C:\\path\\to\\Splitting" "C:\\path\\to\\Dataset"           DRY RUN: report only
  py prepare_split.py "C:\\path\\to\\Splitting" "C:\\path\\to\\Dataset" --write   also copy the files

Needs Pillow and numpy (you already have both from the injection helper).
The Dataset folder must be OUTSIDE the Splitting folder.

What it does
 1. Reads every source folder (images/ + labels/ + data.yaml or classes.txt, at any depth).
 2. Remaps each source's class IDs to ONE master list (MASTER below), matching by class NAME.
 3. Groups images that must stay together, so near-duplicates never straddle two splits:
      PUBLIC     same name before '.rf.' (augmented copies, rotate_/sharp_ copies, copies that
                 differ only by a keep_/rem_/rean_ prefix) + visually near-identical images
                 (perceptual hash)
      REAL       frames of one video (name before '_f000123'), 'IMG_1234(1)' copies, + near-identical images
      SYNTHETIC  same background (bg_01 / bg-01 are the same background; '(1)' variants are merged)
 4. Assigns whole groups to train / val / test, source by source, trying to hit the RATIOS for
    images AND for every class (rare classes count as much as faces).
 5. Prints a report. Writes split_manifest.csv and split_report.csv to the current folder.
    With --write it also copies images and remapped labels into Dataset/{train,val,test}/ and
    writes Dataset/data.yaml.
Your original folders are never modified.
"""
import csv
import json
import random
import re
import shutil
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

# ----------------------------- settings you may edit -----------------------------
MASTER = ["credit_card", "document", "face", "id_card", "license_plate", "screen"]
RATIOS = {                          # (train, val, test) for each source group
    "PUBLIC":    (0.70, 0.15, 0.15),
    "REAL":      (0.60, 0.15, 0.25),
    "SYNTHETIC": (0.80, 0.20, 0.00),   # synthetic kept out of test on purpose
}
SEED = 42
HASH_DISTANCE = 5                   # near-duplicate threshold, in bits out of 64 (0 = identical-looking only)
MERGE_BY_SIMILARITY = {"PUBLIC": True, "REAL": True, "SYNTHETIC": False}
AUG_PREFIXES = ("rotate_", "sharp_", "flip_", "blur_", "noise_", "bright_", "dark_")
MAX_NAME_MERGE = 4                  # PUBLIC: merge names that differ only by a keep_/rem_/rean_ prefix,
                                    # but only if at most this many images share the name (truncated or
                                    # generic names are NOT merged)
MAX_BUCKET = 400                    # skip absurdly crowded hash buckets (e.g. all-black images)
MIN_IMAGES_WARN = 30                # warn when val/test has fewer images than this for a class
CACHE_FILE = "prepare_split_hash_cache.json"
# ---------------------------------------------------------------------------------

IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
SPLITS = ("train", "val", "test")
PREFIX_RE = re.compile(r"^pub:(keep|rem|rean)_[0-9a-fA-F]{4,}_")


# ------------------------------- class names -------------------------------------
def read_names(folder):
    """{class_id: class_name} from data.yaml, else classes.txt."""
    yp = folder / "data.yaml"
    if yp.exists():
        text = yp.read_text(encoding="utf-8", errors="ignore")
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
            return dict(enumerate(s.strip().strip("'\"") for s in inline.group(1).split(",") if s.strip()))
        block = re.search(r"^names:\s*\n((?:[ \t]+\d+\s*:.*\n?)+)", text, re.M)
        if block:
            out = {}
            for line in block.group(1).splitlines():
                m = re.match(r"\s*(\d+)\s*:\s*(.+?)\s*$", line)
                if m:
                    out[int(m.group(1))] = m.group(2).strip("'\"")
            return out
    cp = folder / "classes.txt"
    if cp.exists():
        lines = cp.read_text(encoding="utf-8", errors="ignore").splitlines()
        return {i: s.strip() for i, s in enumerate(l for l in lines if l.strip())}
    return {}


# ------------------------------- grouping keys -----------------------------------
def name_key(grp, folder_tag, stem):
    base = stem.split(".rf.")[0]
    if grp == "PUBLIC":
        for p in AUG_PREFIXES:
            if base.lower().startswith(p):
                base = base[len(p):]
                break
        return "pub:" + base
    if grp == "REAL":
        base = re.sub(r"_f\d+$", "", base)       # video frame -> video id
        base = re.sub(r"\(\d+\)$", "", base)     # IMG_2532(1) -> IMG_2532
        return "real:" + base
    token = base.split("__")[0]                  # SYNTHETIC: first token = background
    token = re.sub(r"\(\d+\)$", "", token).strip().lower()
    token = re.sub(r"^bg[-_ ]?0*(\d+)$", r"bg\1", token)
    return f"syn:{folder_tag}:{token}"


class DSU:
    def __init__(self, n):
        self.p = list(range(n))

    def find(self, x):
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return False
        self.p[rb] = ra
        return True


def dhash(path):
    """64-bit difference hash; similar-looking images get hashes a few bits apart."""
    try:
        with Image.open(path) as im:
            im.draft("L", (64, 64))
            resample = Image.Resampling.BILINEAR if hasattr(Image, "Resampling") else Image.BILINEAR
            a = np.asarray(im.convert("L").resize((9, 8), resample), dtype=np.int16)
        v = 0
        for bit in (a[:, 1:] > a[:, :-1]).flatten():
            v = (v << 1) | int(bit)
        return v
    except Exception:
        return None


def merge_similar(idxs, hashes, dsu, dist):
    """Union images whose hashes differ by <= dist bits (pigeonhole bucketing)."""
    chunks = dist + 1
    bounds = [round(i * 64 / chunks) for i in range(chunks + 1)]
    merged = skipped = 0
    for c in range(chunks):
        lo, hi = bounds[c], bounds[c + 1]
        mask = (1 << (hi - lo)) - 1
        buckets = defaultdict(list)
        for i in idxs:
            if hashes.get(i) is not None:
                buckets[(hashes[i] >> lo) & mask].append(i)
        for members in buckets.values():
            if len(members) < 2:
                continue
            if len(members) > MAX_BUCKET:
                skipped += 1
                continue
            for a in range(len(members)):
                ha = hashes[members[a]]
                for b in range(a + 1, len(members)):
                    if bin(ha ^ hashes[members[b]]).count("1") <= dist and dsu.union(members[a], members[b]):
                        merged += 1
    return merged, skipped


# ------------------------------- split assignment --------------------------------
def assign(groups, ratios, rng):
    """Greedy: place big/rare groups first, each into the split that needs it most."""
    tot_img = sum(g["n"] for g in groups)
    tot_cls = Counter()
    for g in groups:
        tot_cls.update(g["cnt"])
    active = [k for k in range(3) if ratios[k] > 0]
    a_img = [0] * 3
    a_cls = [Counter() for _ in range(3)]

    def weight(g):
        return g["n"] / tot_img + sum(v / tot_cls[c] for c, v in g["cnt"].items())

    for g in sorted(groups, key=lambda g: (-weight(g), rng.random())):
        best, best_s = None, None
        for k in active:
            # how far BEHIND its own target is split k (fill ratio), weighted by what this group brings.
            # Using the fill ratio (not the raw deficit) keeps small splits from being starved of
            # dense images, which is what skewed the face boxes toward train in the first version.
            s = (g["n"] / tot_img) * (1 - a_img[k] / (ratios[k] * tot_img))
            for c, v in g["cnt"].items():
                s += (v / tot_cls[c]) * (1 - a_cls[k][c] / (ratios[k] * tot_cls[c]))
            if best_s is None or s > best_s:
                best, best_s = k, s
        g["split"] = best
        a_img[best] += g["n"]
        a_cls[best].update(g["cnt"])


# ----------------------------------- main ----------------------------------------
def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    write = "--write" in sys.argv
    if len(args) < 2:
        print(__doc__)
        sys.exit(1)
    root, out = Path(args[0]).resolve(), Path(args[1]).resolve()
    if out == root or root in out.parents:
        sys.exit("The Dataset folder must be OUTSIDE the Splitting folder.")
    if write and out.exists() and any(out.iterdir()):
        sys.exit(f"{out} already has files. Use an empty or new folder so splits are never mixed.")
    rng = random.Random(SEED)

    # 1. collect records -------------------------------------------------------
    sources = sorted({p.parent for p in root.rglob("images")
                      if p.is_dir() and (p.parent / "labels").is_dir()})
    if not sources:
        sys.exit(f"No source folders (with images/ and labels/) found under {root}")
    records, tag_count = [], Counter()
    print("Sources:")
    for src in sources:
        rel = src.relative_to(root).as_posix()
        grp = rel.split("/")[0].split()[0].strip(",").upper()
        if grp not in RATIOS:
            sys.exit(f"Don't know source group '{grp}' for folder '{rel}'. Expected one of {list(RATIOS)}.")
        names = read_names(src)
        if not names:
            sys.exit(f"No data.yaml or classes.txt in {rel}")
        bad = sorted(n for n in names.values() if n not in MASTER)
        if bad:
            sys.exit(f"{rel}: class names not in MASTER list: {bad}")
        remap = {cid: MASTER.index(n) for cid, n in names.items()}
        tag_count[grp] += 1
        tag = f"{grp.lower()[:3]}{tag_count[grp]}"
        folder_tag = rel.split("/")[-1]
        labels = {p.stem: p for p in (src / "labels").rglob("*.txt")}
        n_here = 0
        for ip in sorted((src / "images").rglob("*")):
            if ip.suffix.lower() not in IMG_EXT:
                continue
            lp = labels.get(ip.stem)
            cnt = Counter()
            if lp is not None:
                for line in lp.read_text(encoding="utf-8", errors="ignore").splitlines():
                    parts = line.split()
                    if parts:
                        cid = int(float(parts[0]))
                        if cid not in remap:
                            sys.exit(f"{lp}: class id {cid} is not in this folder's class list")
                        cnt[MASTER[remap[cid]]] += 1
            key = name_key(grp, folder_tag, ip.stem)
            records.append(dict(grp=grp, tag=tag, img=ip, lab=lp, remap=remap, cnt=cnt,
                                rel=ip.relative_to(root).as_posix(), key=key,
                                skey=PREFIX_RE.sub("pub:", key, count=1)))
            n_here += 1
        print(f"  {rel}  ->  group {grp}, tag '{tag}', {n_here:,} images")

    # PUBLIC: copies of one original that differ only by a keep_/rem_/rean_ prefix belong together.
    # Only merge when few images share the stripped name (truncated/generic names are left alone).
    shared = Counter(r["skey"] for r in records if r["grp"] == "PUBLIC")
    for r in records:
        if r["grp"] == "PUBLIC" and shared[r["skey"]] <= MAX_NAME_MERGE:
            r["key"] = r["skey"]

    # 2. perceptual hashes (cached) ---------------------------------------------
    cache_path = Path(CACHE_FILE)
    cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}
    need = [i for i, r in enumerate(records) if MERGE_BY_SIMILARITY[r["grp"]]]
    todo = [i for i in need if records[i]["rel"] not in cache]
    if todo:
        print(f"\nHashing {len(todo):,} images for near-duplicate detection (first run can take a few minutes)...")
        with ThreadPoolExecutor(max_workers=8) as ex:
            for i, h in zip(todo, ex.map(lambda i: dhash(records[i]["img"]), todo)):
                cache[records[i]["rel"]] = None if h is None else format(h, "016x")
        cache_path.write_text(json.dumps(cache))
    hashes = {i: (int(cache[records[i]["rel"]], 16) if cache.get(records[i]["rel"]) else None) for i in need}

    # 3. group, then split, one source group at a time -------------------------
    dsu = DSU(len(records))
    by_grp = defaultdict(list)
    for i, r in enumerate(records):
        by_grp[r["grp"]].append(i)
    group_objs = {}
    for grp, idxs in by_grp.items():
        first = {}
        for i in idxs:
            k = records[i]["key"]
            if k in first:
                dsu.union(first[k], i)
            else:
                first[k] = i
        n_name_groups = len({dsu.find(i) for i in idxs})
        merged = skipped = 0
        if MERGE_BY_SIMILARITY[grp]:
            merged, skipped = merge_similar(idxs, hashes, dsu, HASH_DISTANCE)
        members = defaultdict(list)
        for i in idxs:
            members[dsu.find(i)].append(i)
        groups = []
        for root_i, mem in members.items():
            cnt = Counter()
            for i in mem:
                cnt.update(records[i]["cnt"])
            groups.append(dict(key=records[root_i]["key"], n=len(mem), cnt=cnt, members=mem))
        assign(groups, RATIOS[grp], rng)
        for g in groups:
            for i in g["members"]:
                records[i]["split"] = SPLITS[g["split"]]
                records[i]["group"] = g["key"]
                records[i]["gsize"] = g["n"]
        group_objs[grp] = groups
        big = sorted(groups, key=lambda g: -g["n"])[:5]
        print(f"\n=== {grp}: {len(idxs):,} images -> {n_name_groups:,} groups by name -> {len(groups):,} after "
              f"similarity merge ({merged:,} merges, {skipped} crowded buckets skipped) ===")
        print("  largest groups:", [(g["key"][:40], g["n"]) for g in big])
        pref = Counter(re.split(r"[_\-. (]", records[i]["img"].stem)[0] for i in idxs)
        print("  most common name prefixes:", pref.most_common(8))

    # 4. report ---------------------------------------------------------------
    n_img = {s: Counter() for s in SPLITS}
    box = {s: Counter() for s in SPLITS}
    imgc = {s: Counter() for s in SPLITS}
    for r in records:
        n_img[r["split"]][r["grp"]] += 1
        box[r["split"]].update(r["cnt"])
        for c in r["cnt"]:
            imgc[r["split"]][c] += 1
    print("\n=== Images per split ===")
    print(f"{'source':<12}" + "".join(f"{s:>10}" for s in SPLITS) + f"{'total':>10}")
    for grp in RATIOS:
        row = [n_img[s][grp] for s in SPLITS]
        print(f"{grp:<12}" + "".join(f"{v:>10,}" for v in row) + f"{sum(row):>10,}")
    tot_row = [sum(n_img[s].values()) for s in SPLITS]
    print(f"{'ALL':<12}" + "".join(f"{v:>10,}" for v in tot_row) + f"{sum(tot_row):>10,}")
    print("  shares: " + "  ".join(f"{s} {v / sum(tot_row):.1%}" for s, v in zip(SPLITS, tot_row)))

    print("\n=== Per class, all sources ===")
    print(f"{'class':<15}{'boxes':>10}   {'train':>7}{'val':>7}{'test':>7}   images: {'train':>7}{'val':>7}{'test':>7}")
    warnings = []
    rep_rows = []
    for c in MASTER:
        tb = sum(box[s][c] for s in SPLITS)
        sh = [box[s][c] / tb if tb else 0 for s in SPLITS]
        im = [imgc[s][c] for s in SPLITS]
        print(f"{c:<15}{tb:>10,}   {sh[0]:>7.1%}{sh[1]:>7.1%}{sh[2]:>7.1%}   "
              f"        {im[0]:>7,}{im[1]:>7,}{im[2]:>7,}")
        for s, i_ in zip(SPLITS, im):
            rep_rows.append([s, c, box[s][c], i_])
            if s in ("val", "test") and i_ < MIN_IMAGES_WARN:
                warnings.append(f"{c}: only {i_} images in {s}")
    if warnings:
        print("\nWARNINGS (too few images for a reliable score):")
        for w in warnings:
            print("  -", w)

    print("\n=== Boxes per image that contains the class (density) ===")
    print(f"{'class':<15}{'train':>9}{'val':>9}{'test':>9}")
    for c in MASTER:
        d = [box[s][c] / imgc[s][c] if imgc[s][c] else 0 for s in SPLITS]
        print(f"{c:<15}" + "".join(f"{v:>9.2f}" for v in d))
    all_groups = [g for gs in group_objs.values() for g in gs]
    print("\nDensest groups (most boxes):")
    for g in sorted(all_groups, key=lambda g: -sum(g["cnt"].values()))[:5]:
        print(f"  {g['key'][:50]:<52}{g['n']:>6,} images {sum(g['cnt'].values()):>8,} boxes  -> {SPLITS[g['split']]}")

    with open("split_manifest.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["split", "source_tag", "group", "group_size", "new_name", "original_path", "boxes_total"] + MASTER)
        for r in records:
            w.writerow([r["split"], r["tag"], r["group"], r["gsize"], f'{r["tag"]}__{r["img"].name}', r["rel"],
                        sum(r["cnt"].values())] + [r["cnt"][c] for c in MASTER])
    with open("split_report.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["split", "class", "boxes", "images_with_class"])
        w.writerows(rep_rows)
    print("\nSaved split_manifest.csv and split_report.csv in the current folder.")

    # 5. write ----------------------------------------------------------------
    if not write:
        print("\nDRY RUN: nothing was copied. Re-run with --write when the report looks right.")
        return
    for s in SPLITS:
        (out / s / "images").mkdir(parents=True, exist_ok=True)
        (out / s / "labels").mkdir(parents=True, exist_ok=True)
    for r in records:
        stem = f'{r["tag"]}__{r["img"].stem}'
        shutil.copy2(r["img"], out / r["split"] / "images" / (stem + r["img"].suffix))
        lines = []
        if r["lab"] is not None:
            for line in r["lab"].read_text(encoding="utf-8", errors="ignore").splitlines():
                parts = line.split()
                if parts:
                    parts[0] = str(r["remap"][int(float(parts[0]))])
                    lines.append(" ".join(parts))
        (out / r["split"] / "labels" / (stem + ".txt")).write_text("\n".join(lines) + ("\n" if lines else ""),
                                                                  encoding="utf-8")
    yaml_text = (f"path: {out.as_posix()}\ntrain: train/images\nval: val/images\ntest: test/images\nnames:\n"
                 + "".join(f"  {i}: {n}\n" for i, n in enumerate(MASTER)) + f"nc: {len(MASTER)}\n")
    (out / "data.yaml").write_text(yaml_text, encoding="utf-8")
    print(f"\nWrote {len(records):,} images + labels and data.yaml to {out}")


if __name__ == "__main__":
    main()