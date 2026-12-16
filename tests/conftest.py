"""Every test starts without the machine's own worker, TLS, proxy or image settings.

A test that checks one of these settings sets it itself; otherwise a CA bundle, image digest or proxy on the machine
would change what the SDK computes or which network path httpx takes.
"""

import pytest

OUTSIDE_SETTINGS = (
    "OILAB_API_URL",
    "OILAB_SERVICE_KEY",
    "OILAB_SERVICE_KEY_FILE",
    "OILAB_WORKER_KEY",
    "CREDENTIALS_DIRECTORY",
    "OILAB_IMAGE_DIGEST",
    "OILAB_CA_BUNDLE",
    "SSL_CERT_FILE",
    "SSL_CERT_DIR",
    "HTTPS_PROXY",
    "HTTP_PROXY",
    "ALL_PROXY",
    "NO_PROXY",
    "https_proxy",
    "http_proxy",
    "all_proxy",
    "no_proxy",
)


@pytest.fixture(autouse=True)
def without_outside_settings(monkeypatch):
    for name in OUTSIDE_SETTINGS:
        monkeypatch.delenv(name, raising=False)
