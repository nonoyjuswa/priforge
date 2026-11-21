from types import SimpleNamespace

from priforge import audit
from priforge.config import resolve_paths


def make(root, images=(), labels=(), where=''):
    (root / where / 'images').mkdir(parents=True, exist_ok=True)
    (root / where / 'labels').mkdir(parents=True, exist_ok=True)
    for s in images:
        (root / where / 'images' / f'{s}.jpg').write_bytes(b'x')
    for s in labels:
        (root / where / 'labels' / f'{s}.txt').write_text('0 0.5 0.5 0.1 0.1\n')


def args(root, **kw):
    base = dict(dir=str(root), search=[], move=False, restore=False, paths=resolve_paths(root))
    base.update(kw)
    return SimpleNamespace(**base)


def test_clean_dataset_returns_zero(tmp_path):
    make(tmp_path, images=['a', 'b'], labels=['a', 'b'])
    assert audit.run(args(tmp_path)) == 0


def test_orphans_detected_and_reported_without_changes(tmp_path):
    make(tmp_path, images=['a', 'b'], labels=['a', 'c'])
    assert audit.run(args(tmp_path)) == 1
    assert (tmp_path / 'images' / 'b.jpg').exists()          # report-only: nothing moved
    assert not (tmp_path / audit.QUARANTINE).exists()


def test_move_quarantines_instead_of_deleting(tmp_path):
    make(tmp_path, images=['a', 'b'], labels=['a', 'c'])
    assert audit.run(args(tmp_path, move=True)) == 0          # live folders are clean afterwards
    q = tmp_path / audit.QUARANTINE
    assert (q / 'images' / 'b.jpg').exists()
    assert (q / 'labels' / 'c.txt').exists()


def test_search_copies_partner_then_restore_reunites_pair(tmp_path):
    ds, old = tmp_path / 'ds', tmp_path / 'old'
    make(ds, images=['a', 'b'], labels=['a'])
    make(old, labels=['b'])
    audit.run(args(ds, move=True, search=[str(old)]))
    assert (old / 'labels' / 'b.txt').exists()                # partner copied, never moved from source
    audit.run(args(ds, restore=True))
    assert (ds / 'images' / 'b.jpg').exists() and (ds / 'labels' / 'b.txt').exists()
    assert audit.run(args(ds)) == 0


def test_duplicate_stem_is_a_problem(tmp_path):
    make(tmp_path, images=['a'], labels=['a'])
    (tmp_path / 'images' / 'a.png').write_bytes(b'x')
    assert audit.run(args(tmp_path)) == 1