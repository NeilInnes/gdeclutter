import os
import sys
from gdeclutter.cli import main

def setup_runtime_environment() -> None:

    # Force UTF-8 standard output for Click
    if sys.stdout.encoding != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")
    if sys.stderr.encoding != "utf-8":
        sys.stderr.reconfigure(encoding="utf-8")

    os.environ["PYTHONIOENCODING"] = "utf-8"
    os.environ["RICH_LEGACY_WINDOWS"] = "0"

    os.environ.setdefault("FORCE_COLOR", "1")
    os.environ.setdefault("COLORTERM", "truecolor")


if __name__ == "__main__":
    setup_runtime_environment()
    main()