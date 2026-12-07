"""Production entry point for the standalone Career-Ops desktop suite."""
import os
from pathlib import Path


def main(argv=None):
    # Browser profiles, workbooks, and legacy config defaults are repo-relative.
    os.chdir(Path(__file__).resolve().parent)
    from career_ops_ui import main as launch
    return launch(argv)


if __name__ == '__main__':
    raise SystemExit(main())
