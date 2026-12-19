"""Entry script used only by PyInstaller (gui/app.py uses relative imports and cannot be a script)."""
import sys

from gui.app import main

if __name__ == "__main__":
    sys.exit(main())
