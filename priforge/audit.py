"""Audit a YOLO dataset folder (images/ + labels/).

Replaces find_orphans.py, move_orphans.py and find_partners.py.

  priforge audit                          report only - changes nothing
  priforge audit --move                   quarantine unmatched files into <dir>/_orphans
  priforge audit --search D:\\old --move   also hunt for each missing partner elsewhere
                                          (partners are COPIED into _orphans, never moved)
  priforge audit --restore                move complete image+label pairs back from _orphans

Exit code: 0 = clean, 1 = problems found in the live folders, 2 = bad input.
"""
from __future__ import annotations

import csv
import shutil
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from .common import IMAGE_EXTS, LABEL_EXT, die

QUARANTINE = '_orphans'


# ---------------------------------------------------------------- scanning --
def _index(folder: Path, exts):
    """stem -> [files], for the files in `folder` with a matching extension."""
    by_stem = defaultdict(list)
    if folder.is_dir():
        for p in sorted(folder.iterdir(), key=lambda f: f.name.lower()):
            if p.is_file() and p.suffix.lower() in exts:
                by_stem[p.stem].append(p)
    return by_stem


def _unexpected(folder: Path, exts):
    if not folder.is_dir():
        return []
    return [p for p in sorted(folder.iterdir(), key=lambda f: f.name.lower())
            if p.is_dir() or p.suffix.lower() not in exts]


def origin(stem):
    """Injection-helper names look like  background__class__mockup__001_3objects."""
    parts = stem.split('__')
    return parts[:3] if len(parts) >= 4 else ['?', '?', '?']


@dataclass
class Audit:
    root: Path
    images: dict        # stem -> Path (live folder)
    labels: dict
    dup_images: dict    # stem -> [paths]: one stem with several image files (a.jpg + a.png)
    unexpected: list    # files/folders that are not images (in images/) or .txt (in labels/)
    in_quarantine: int

    @property
    def no_label(self):
        return sorted(self.images.keys() - self.labels.keys())

    @property
    def no_image(self):
        return sorted(self.labels.keys() - self.images.keys())

    @property
    def empty(self):
        """Label files with no boxes. Valid for background-only images, so informational."""
        return sorted(s for s, p in self.labels.items() if p.stat().st_size <= 1)

    @property
    def has_problems(self):
        return bool(self.no_label or self.no_image or self.dup_images)


def scan(root: Path) -> Audit:
    imgs = _index(root / 'images', IMAGE_EXTS)
    lbls = _index(root / 'labels', {LABEL_EXT})
    q = root / QUARANTINE
    n_q = sum(1 for sub in ('images', 'labels') if (q / sub).is_dir()
              for f in (q / sub).iterdir() if f.is_file())
    return Audit(
        root,
        {s: ps[0] for s, ps in imgs.items()},
        {s: ps[0] for s, ps in lbls.items()},
        {s: ps for s, ps in imgs.items() if len(ps) > 1},
        _unexpected(root / 'images', IMAGE_EXTS) + _unexpected(root / 'labels', {LABEL_EXT}),
        n_q)


def find_partners(audit: Audit, search_roots):
    """Look elsewhere for the missing half of each orphan.

    Returns {(kind_of_partner, stem): path}.  The dataset's own images/, labels/ and
    quarantine folders are skipped.
    """
    root = audit.root
    skip = [(root / 'images').resolve(), (root / 'labels').resolve(), (root / QUARANTINE).resolve()]
    want = {'image': set(audit.no_image), 'label': set(audit.no_label)}   # missing kinds
    found = {}
    for sr in search_roots:
        for p in Path(sr).rglob('*'):
            if not p.is_file():
                continue
            ext = p.suffix.lower()
            kind = 'image' if ext in IMAGE_EXTS else 'label' if ext == LABEL_EXT else None
            if kind is None or p.stem not in want[kind]:        # cheap filter first
                continue
            if any(s in p.resolve().parents for s in skip):
                continue
            found.setdefault((kind, p.stem), p)
    return found


# ----------------------------------------------------------------- actions --
def _transfer(src: Path, dst_dir: Path, move: bool) -> bool:
    """Move or copy into dst_dir. Never overwrites; returns False if the name is taken."""
    dst_dir.mkdir(parents=True, exist_ok=True)
    dst = dst_dir / src.name
    if dst.exists():
        return False
    (shutil.move if move else shutil.copy2)(str(src), str(dst))
    return True


def restore(root: Path) -> int:
    """Move complete image+label pairs from the quarantine folder back into the dataset."""
    q = root / QUARANTINE
    qi, ql = _index(q / 'images', IMAGE_EXTS), _index(q / 'labels', {LABEL_EXT})
    pairs = sorted(qi.keys() & ql.keys())
    if not pairs:
        print(f'Nothing to restore: no complete image+label pair in {q}')
        return 0
    n = 0
    for s in pairs:
        img, lbl = qi[s][0], ql[s][0]
        di, dl = root / 'images' / img.name, root / 'labels' / lbl.name
        if di.exists() or dl.exists():
            print(f'  skip {s}: a file with that name already exists in the dataset')
            continue
        shutil.move(str(img), str(di))
        shutil.move(str(lbl), str(dl))
        n += 1
    print(f'Restored {n} pair(s) into {root}')
    return 0


def _section(title, stems):
    print(f'\n{title} ({len(stems)}):')
    for s in stems[:50]:
        print('  ', s)
    if len(stems) > 50:
        print(f'   ... and {len(stems) - 50} more (see audit_report.csv)')


# --------------------------------------------------------------------- CLI --
def add_arguments(ap):
    ap.add_argument('--dir', default=None,
                    help='dataset folder containing images/ and labels/ (default: <data>/corrected)')
    ap.add_argument('--search', nargs='*', default=[], metavar='FOLDER',
                    help='folders to search for the missing partner of each orphan')
    ap.add_argument('--move', action='store_true',
                    help=f'quarantine unmatched files into <dir>/{QUARANTINE} (default: report only)')
    ap.add_argument('--restore', action='store_true',
                    help=f'move complete image+label pairs back out of <dir>/{QUARANTINE}')


def run(args) -> int:
    root = Path(args.dir) if args.dir else args.paths.corrected
    if not (root / 'images').is_dir() and not (root / 'labels').is_dir():
        die(f'No images/ or labels/ folder in {root}\n'
            f'Pass the dataset folder with --dir, or set --data-dir / PRIFORGE_HOME.')
    if args.restore:
        return restore(root)

    audit = scan(root)
    print(f'{root}\n  {len(audit.images)} images, {len(audit.labels)} labels, '
          f'{audit.in_quarantine} file(s) in {QUARANTINE}')
    _section('Images without a label', audit.no_label)
    _section('Labels without an image', audit.no_image)
    _section('Duplicate image stems (same name, different extension)',
             [f'{s}: ' + ', '.join(p.name for p in ps) for s, ps in sorted(audit.dup_images.items())])
    if audit.empty:
        print(f'\nEmpty label files: {len(audit.empty)} (fine for background-only images)')
    if audit.unexpected:
        print(f'\nUnexpected items: ' + ', '.join(p.name for p in audit.unexpected[:10])
              + (' ...' if len(audit.unexpected) > 10 else ''))

    partners = find_partners(audit, args.search) if args.search else {}
    q = root / QUARANTINE
    todo = ([(s, 'missing label', audit.images[s], 'label') for s in audit.no_label]
            + [(s, 'missing image', audit.labels[s], 'image') for s in audit.no_image])
    rows = []
    for stem, problem, existing, need in todo:
        hit = partners.get((need, stem))
        action = ''
        if args.move:
            ex_sub, pt_sub = ('images', 'labels') if need == 'label' else ('labels', 'images')
            action = 'quarantined' if _transfer(existing, q / ex_sub, move=True) else 'name taken in quarantine'
            if hit:
                action += '; partner copied' if _transfer(hit, q / pt_sub, move=False) else '; partner name taken'
        if args.search:
            print(f'  {"FOUND" if hit else "-----":5} {stem}' + (f'  <- {hit}' if hit else ''))
        rows.append([stem, problem, action, str(hit or ''), *origin(stem)])

    if rows:
        report = root / 'audit_report.csv'
        with report.open('w', newline='', encoding='utf-8') as f:
            w = csv.writer(f)
            w.writerow(['stem', 'problem', 'action', 'partner_found_at', 'background', 'class', 'mockup'])
            w.writerows(rows)
        print(f'\nReport: {report}')
        if args.move:
            print(f'Quarantined files are in {q}. Once a pair is complete there, run:  priforge audit --restore')
        else:
            print('Nothing was changed. Add --move to quarantine the orphans.')
    else:
        print('\nNo orphans.')
    return 1 if scan(root).has_problems else 0