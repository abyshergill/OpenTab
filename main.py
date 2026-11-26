"""Launch OpenTab:  python main.py [--demo] [--light] [--split] [--sheet]   (same as: python -m opentab)"""
import sys

from opentab.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
