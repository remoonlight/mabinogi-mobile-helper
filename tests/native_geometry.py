import json
import hashlib
from functools import lru_cache
from pathlib import Path

import numpy as np

from mm_assist.life_plan.game_stop import ClientGeometry


@lru_cache(maxsize=1)
def archived_frames():
    return json.loads((Path(__file__).parent / 'fixtures/frame_geometry.json').read_text(encoding='utf-8'))


def archived_frame(path):
    relative = Path(path).resolve().relative_to(Path(__file__).resolve().parents[1]).as_posix()
    return archived_frames()[relative]


def recorded_geometry(path):
    row = archived_frame(path)
    return ClientGeometry((row['height'], row['width']))


def synthetic_frame(path):
    row = archived_frame(path)
    frame = np.empty((row['height'], row['width'], 3), dtype=np.uint8)
    frame[:] = [16 + int(row['sha256'][i:i + 2], 16) % 224 for i in (0, 2, 4)]
    return frame


def fixture_sha256(path):
    path = Path(path)
    if path.suffix.lower() == '.png':
        return archived_frame(path)['sha256']
    return hashlib.sha256(path.read_bytes()).hexdigest()
