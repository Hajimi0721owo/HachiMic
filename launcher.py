"""Use the system Python for planning, before any heavy packages are installed."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from studio.cli import main

if __name__ == "__main__":
    main()
