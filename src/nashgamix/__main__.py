"""Entry point for python -m nashgamix and the standalone Windows build."""

from multiprocessing import freeze_support

if __name__ == "__main__":
    # Dispatch frozen solver and PDF workers before parsing command-line options.
    freeze_support()

    from nashgamix.cli import main

    raise SystemExit(main())
