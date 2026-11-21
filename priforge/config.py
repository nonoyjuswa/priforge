"""Where Priforge keeps its data. No machine-specific paths live in the code.

The data folder is chosen in this order:
  1. --data-dir on the command line
  2. the PRIFORGE_HOME environment variable
  3. ./data   (relative to where you run the command)

Everything else is a sub-folder of it, and most commands also let you override
a single folder with its own option (e.g. --out, --source, --dir).
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ENV_HOME = 'PRIFORGE_HOME'


@dataclass(frozen=True)
class Paths:
    home: Path

    @property
    def videos(self): return self.home / 'videos'              # source videos
    @property
    def backgrounds(self): return self.home / 'backgrounds'    # frames / table photos
    @property
    def mockups(self): return self.home / 'mockups'            # transparent PNG mock-ups
    @property
    def output(self): return self.home / 'output'              # synthetic composites + labels
    @property
    def profiles(self): return self.home / 'profiles'          # per-background table profiles
    @property
    def real(self): return self.home / 'real'                  # real, unlabeled images
    @property
    def prelabeled(self): return self.home / 'prelabeled'      # draft labels from the model
    @property
    def corrected(self): return self.home / 'corrected'        # hand-corrected images/ + labels/
    @property
    def runs(self): return self.home / 'runs' / 'priforge'     # YOLO training runs
    @property
    def settings_file(self): return self.home / 'priforge_settings.json'
    @property
    def error_log(self): return self.home / 'priforge_errors.log'


def resolve_paths(data_dir=None) -> Paths:
    raw = data_dir or os.environ.get(ENV_HOME) or 'data'
    return Paths(Path(raw).expanduser().resolve())