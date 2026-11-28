"""The `priforge` command: one entry point for the whole pipeline.

    priforge frames  clip.mp4 --seconds 0.5
    priforge inject
    priforge train
    priforge label
    priforge audit --move
    priforge convert "D:\\photos" --keep

Common option on every command:  --data-dir FOLDER  (or set PRIFORGE_HOME).
Run `priforge <command> --help` for that command's options.
"""
from __future__ import annotations

import argparse
import importlib
import sys

from . import __version__
from .config import resolve_paths

# command -> (module, function that adds its options, function that runs it, help text)
COMMANDS = {
    'frames':  ('priforge.video_frames', 'add_arguments', 'run', 'extract frames from videos into images'),
    'inject':  ('priforge.injection_helper', 'add_arguments', 'run', 'open the mock-up injection GUI'),
    'train':   ('priforge.prelabel', 'add_train_arguments', 'cmd_train', 'train YOLO on the synthetic composites'),
    'label':   ('priforge.prelabel', 'add_label_arguments', 'cmd_label', 'draft YOLO labels for real images'),
    'audit':   ('priforge.audit', 'add_arguments', 'run', 'check image/label pairs, quarantine orphans'),
    'convert': ('priforge.convert', 'add_arguments', 'run', 'convert HEIC/PNG/... to JPG'),
    'init':    ('priforge.init', 'add_arguments', 'run', 'create the data folder and its sub-folders'),
}


def build_parser(argv):
    parser = argparse.ArgumentParser(prog='priforge', description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--version', action='version', version=f'priforge {__version__}')
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('--data-dir', default=None,
                        help='folder holding videos/, backgrounds/, mockups/, output/ ... '
                             '(default: $PRIFORGE_HOME, else ./data)')
    sub = parser.add_subparsers(dest='cmd', metavar='command')
    sub.required = True
    chosen = next((a for a in argv if a in COMMANDS), None)
    for name, (module, add_fn, _run_fn, help_) in COMMANDS.items():
        sp = sub.add_parser(name, help=help_, description=help_, parents=[common])
        if name == chosen:          # import only the command that will run (cv2/torch are slow)
            getattr(importlib.import_module(module), add_fn)(sp)
    return parser


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    args = build_parser(argv).parse_args(argv)
    args.paths = resolve_paths(args.data_dir)
    module, _add_fn, run_fn, _help = COMMANDS[args.cmd]
    code = getattr(importlib.import_module(module), run_fn)(args)
    sys.exit(code or 0)


if __name__ == '__main__':
    main()