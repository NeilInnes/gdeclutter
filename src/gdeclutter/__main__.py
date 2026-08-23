import os
import sys
from gdeclutter.cli import main

def setup_runtime_environment() -> None:
    """Ensure PyInstaller binary bundles find bundled resources and writeable caches."""
    if getattr(sys, "frozen", False):
        # We are running inside a PyInstaller binary bundle
        bundle_dir = getattr(
            sys, "_MEIPASS", os.path.abspath(os.path.dirname(__file__))
        )

        cert_path = os.path.join(bundle_dir, "certifi", "cacert.pem")
        if os.path.exists(cert_path):
            os.environ["SSL_CERT_FILE"] = cert_path
            os.environ["REQUESTS_CA_BUNDLE"] = cert_path

        cache_dir = os.path.expanduser("~/.gdeclutter/cache")
        os.makedirs(cache_dir, exist_ok=True)
        os.environ["TLDEXTRACT_CACHE_DIR"] = cache_dir

    # Force UTF-8 standard output for Click on Windows
    if sys.platform.startswith("win"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")

    os.environ.setdefault("FORCE_COLOR", "1")
    os.environ.setdefault("COLORTERM", "truecolor")


if __name__ == "__main__":
    setup_runtime_environment()
    main()