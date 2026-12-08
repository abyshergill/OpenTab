"""Launch OpenTab Desktop UI, MCP Server, or AI CLI:
  Desktop UI:  python main.py [--demo] [--light] [--split] [--sheet] [--bridge]
  MCP Server:  python main.py --mcp [--headless]
  Direct CLI:  python main.py --cli status | list-analyses | configs | run ... | call ...
"""
from pathlib import Path
import sys

_ROOT = str(Path(__file__).resolve().parent)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from opentab.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
