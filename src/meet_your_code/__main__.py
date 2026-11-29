"""Dispatch `python -m meet_your_code` to the same command-line entry as `python -m asbuilt`."""

import sys

from asbuilt.cli import main

sys.exit(main())
