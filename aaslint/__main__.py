"""``python -m aaslint`` = ``aaslint`` (used by the GUI to call the CLI)."""
import sys

from .cli import main

sys.exit(main())
