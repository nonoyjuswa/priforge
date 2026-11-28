"""Create the data folder and its sub-folders, so you can see where everything goes.

    priforge init
    priforge init --data-dir D:\\my_project

Safe to run again: existing folders and files are never touched.
"""
from __future__ import annotations

# (folder, what it is for, fill it yourself?)
LAYOUT = [
    ('videos', 'source videos for `priforge frames`', True),
    ('backgrounds', 'tabletop photos (`frames` saves here, or add your own)', True),
    ('mockups', 'transparent PNGs, one sub-folder per class, e.g. mockups/id_card/', True),
    ('profiles', 'table corners per background (created by the `inject` GUI)', False),
    ('output', 'generated synthetic images + YOLO labels', False),
    ('real', 'your real, unlabelled photos for `priforge label`', True),
    ('prelabeled', 'draft labels written by `priforge label`', False),
    ('corrected', 'your reviewed images/ and labels/', True),
]


def add_arguments(ap):
    pass        # only --data-dir, which every command has


def run(args):
    home = args.paths.home
    print(f'Data folder: {home}\n')
    for name, _what, _fill in LAYOUT:
        (home / name).mkdir(parents=True, exist_ok=True)
    for sub in ('images', 'labels'):
        (home / 'corrected' / sub).mkdir(parents=True, exist_ok=True)
    width = max(len(n) for n, _, _ in LAYOUT) + 1
    for name, what, fill in LAYOUT:
        print(f'  {name + "/":<{width}} {what}' + ('   <- you fill this' if fill else ''))
    print('\nNext: put transparent PNGs in mockups/<class>/ and tabletop photos in backgrounds/,')
    print('then run:  priforge inject')
    print('To use another folder, pass --data-dir or set the PRIFORGE_HOME environment variable.')