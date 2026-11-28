"""Dispatch `python -m asbuilt` to `asbuilt.cli.main` and exit with its status code."""

import sys

from asbuilt.cli import main

sys.exit(main())
