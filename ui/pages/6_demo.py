"""Live fraud demo — Mission Control page."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from ui.demo_dashboard import show  # noqa: E402

show()
