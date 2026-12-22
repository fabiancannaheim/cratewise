"""Entry point of the packaged app (PyInstaller). Kept tiny on purpose."""

import multiprocessing

if __name__ == "__main__":
    # Analysis workers are new processes of this same program; this lets them start.
    multiprocessing.freeze_support()
    from cratewise.launcher import main

    raise SystemExit(main())
