"""PyInstaller entry point."""
import multiprocessing
import sys

from aud_2_sbd.main import main

if __name__ == "__main__":
    # The app starts its worker processes through its own executable, since there is no python in the
    # AppImage. This line is where such a worker turns off into its work, and without it every worker
    # would open another window on Python 3.14 and later.
    multiprocessing.freeze_support()
    sys.exit(main())
