"""Long-running worker stub used by real subprocess lifecycle tests."""

from __future__ import annotations

import argparse
import time
from pathlib import Path


def main() -> None:
    """Report readiness, then remain alive until the parent terminates us."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--instance-token", required=True)
    parser.add_argument("--ready-file", required=True)
    arguments = parser.parse_args()
    Path(arguments.ready_file).write_text(arguments.instance_token, encoding="utf-8")
    while True:
        time.sleep(0.1)


if __name__ == "__main__":
    main()
