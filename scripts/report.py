"""실행 기록(JSONL)을 읽기 좋은 마크다운으로 바꾼다.

  uv run python scripts/report.py runs/replay/<실행>/workspace/runlog.jsonl            # 화면에 출력
  uv run python scripts/report.py <runlog.jsonl> -o report.md
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sensai import report  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("runlog")
    parser.add_argument("-o", "--out")
    args = parser.parse_args()
    text = report.render(report.load(Path(args.runlog)))
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    else:
        print(text)


if __name__ == "__main__":
    main()
