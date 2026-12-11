from __future__ import annotations

import argparse
import json
from pathlib import Path

from mm_assist.memory.readers.ui_stack import Il2CppUiStackReader


def main(argv=None):
    parser = argparse.ArgumentParser(description='生活专项任务只读采证，无游戏输入')
    parser.add_argument('profile', choices=('fishing', 'parttime', 'noticeboard'))
    parser.add_argument('--output', type=Path)
    parser.add_argument('--controls', action='store_true', help='钓鱼：只读当前原生按钮及背包')
    args = parser.parse_args(argv)
    reader = Il2CppUiStackReader()
    diagnostics = {}
    try:
        if args.controls:
            if args.profile != 'fishing':
                parser.error('--controls 目前仅支持 fishing')
            from mm_assist.config import load_config
            from mm_assist.platform.window import find_window
            win = find_window(load_config().window.title_substr)
            fact = reader.read_fishing_state(win.width, win.height, inventory=True, diagnostics=diagnostics) if win else None
            if win is None:diagnostics['error'] = 'no_game_window'
        else:
            fact = reader.read_task_state(args.profile, diagnostics=diagnostics)
        result = {'ok': fact is not None, 'fact': fact, 'diagnostics': diagnostics}
        text = json.dumps(result, ensure_ascii=False, indent=2)
        if args.output is not None:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(text+'\n', encoding='utf-8')
        print(text)
        return 0 if fact is not None else 2
    finally:
        reader.close()


if __name__ == '__main__':
    raise SystemExit(main())
