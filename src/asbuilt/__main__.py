"""Dispatch `python -m asbuilt` to the same command line as `python -m meet_your_code`."""

import sys

from meet_your_code.cli import main

sys.exit(main())
