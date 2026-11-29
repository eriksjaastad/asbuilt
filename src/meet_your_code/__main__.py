"""Dispatch `python -m meet_your_code` to `meet_your_code.cli.main` and exit with its status code."""

import sys

from meet_your_code.cli import main

sys.exit(main())
