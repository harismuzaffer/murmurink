"""`python -m khatt` with another folder in the place of web/, for a test that brings a new version. KHATT_WEB names it."""
import os
from pathlib import Path

from khatt.__main__ import main
from khatt.server import app

if __name__ == "__main__":
    app.WEB = Path(os.environ["KHATT_WEB"])
    main()
