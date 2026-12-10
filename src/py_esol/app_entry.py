"""PyInstaller frozen executable entrypoint."""

import multiprocessing

from py_esol.cli.dispatcher import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
