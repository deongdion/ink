"""``python -m nb_components`` — CLI 와 같은 진입점."""

from __future__ import annotations

import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
