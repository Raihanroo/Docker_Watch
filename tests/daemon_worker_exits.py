"""Worker stub that exits before reporting readiness."""

from __future__ import annotations

import argparse


def main() -> None:
    """Exit immediately to simulate a startup failure."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--instance-token", required=True)
    parser.add_argument("--ready-file", required=True)
    parser.parse_args()
    raise SystemExit(3)


if __name__ == "__main__":
    main()
