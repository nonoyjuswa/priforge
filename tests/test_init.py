from types import SimpleNamespace

from priforge import init
from priforge.config import resolve_paths


def args(root):
    return SimpleNamespace(paths=resolve_paths(root))


def test_init_creates_every_folder(tmp_path):
    root = tmp_path / 'proj'
    init.run(args(root))
    for name, _what, _fill in init.LAYOUT:
        assert (root / name).is_dir()
    assert (root / 'corrected' / 'images').is_dir()
    assert (root / 'corrected' / 'labels').is_dir()


def test_init_is_safe_to_repeat_and_keeps_files(tmp_path):
    root = tmp_path / 'proj'
    init.run(args(root))
    keep = root / 'mockups' / 'mine.png'
    keep.write_bytes(b'x')
    init.run(args(root))
    assert keep.exists()