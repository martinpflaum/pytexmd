"""PyInstaller entry point; imports retain normal package-relative behavior."""
import multiprocessing

from app.PytexmdDesktop.backend import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
