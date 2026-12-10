import os
from pathlib import Path
import subprocess
import sys
import threading
import time

import pytest

from mm_assist.platform import win_spawn


@pytest.mark.skipif(sys.platform != "win32", reason="Windows handle inheritance")
def test_logged_child_cannot_keep_parent_output_pipe_open(tmp_path):
    child = tmp_path / "child.py"
    child.write_text(
        "from pathlib import Path\n"
        "import time\n"
        "Path('ready').touch()\n"
        "deadline = time.monotonic() + 10\n"
        "while not Path('release').exists() and time.monotonic() < deadline:\n"
        "    time.sleep(.01)\n"
        "Path('finished').touch()\n",
        encoding="utf8",
    )
    parent = tmp_path / "parent.py"
    parent.write_text(
        "from pathlib import Path\n"
        "import os, sys\n"
        "from mm_assist.platform.win_spawn import spawn_logged\n"
        "spawn_logged([sys.executable, 'child.py'], cwd=Path.cwd(), env=os.environ.copy(),\n"
        "    stdout_path=Path('child.out'), stderr_path=Path('child.err'))\n"
        "print('spawned', flush=True)\n",
        encoding="utf8",
    )
    env = dict(os.environ, PYTHONPATH=str(Path(win_spawn.__file__).parents[2]))
    process = win_spawn.popen_hidden(
        [sys.executable, str(parent)], cwd=tmp_path, env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf8",
    )
    collected = []
    done = threading.Event()

    def collect():
        collected.append(process.communicate())
        done.set()

    reader = threading.Thread(target=collect)
    reader.start()
    try:
        deadline = time.monotonic() + 6
        while not (tmp_path / "ready").exists() and time.monotonic() < deadline:
            time.sleep(.01)
        assert (tmp_path / "ready").exists()
        process.wait(timeout=3)
        closed_before_release = done.wait(1)
        assert not (tmp_path / "finished").exists()
    finally:
        (tmp_path / "release").touch()
        reader.join(5)
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=3)
    assert not reader.is_alive()
    assert process.returncode == 0, collected
    assert collected[0][0] == "spawned\n"
    assert closed_before_release
