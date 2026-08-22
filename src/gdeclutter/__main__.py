import os
import sys
from gdeclutter.cli import main

def setup_ssl_certificates() -> None:
    """Ensure PyInstaller binary bundles find the bundled CA certificate store."""
    if getattr(sys, "frozen", False):
        # We are running inside a PyInstaller binary bundle
        bundle_dir = getattr(
            sys, "_MEIPASS", os.path.abspath(os.path.dirname(__file__))
        )
        cert_path = os.path.join(bundle_dir, "certifi", "cacert.pem")

        if os.path.exists(cert_path):
            os.environ["SSL_CERT_FILE"] = cert_path
            os.environ["REQUESTS_CA_BUNDLE"] = cert_path


if __name__ == "__main__":
    setup_ssl_certificates()
    main()