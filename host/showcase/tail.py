"""Follow a growing text file (the raw ESP32 serial log) like `tail -f`; stdlib only."""

from __future__ import annotations

import sys
import time
from pathlib import Path


def follow(path: Path, poll_s: float = 0.2):
    """Yield complete lines as they are appended; waits for the file to appear."""
    while not path.exists():
        time.sleep(poll_s)
    with path.open(encoding="utf-8", errors="replace") as fh:
        buf = ""
        while True:
            chunk = fh.read()
            if not chunk:
                time.sleep(poll_s)
                continue
            buf += chunk
            *lines, buf = buf.split("\n")
            yield from lines


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: python -m host.showcase.tail FILE")
        return 2
    print(f"raw ESP32 serial log: {args[0]}\n", flush=True)
    try:
        for line in follow(Path(args[0])):
            print(line, flush=True)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
