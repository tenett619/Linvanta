import os
from pathlib import Path
from urllib.parse import urlsplit

from ..mvp.database import DEFAULT_PATH

DEFAULT_STORE = DEFAULT_PATH.with_name("erpnext_inventory.sqlite3")


class IntegrationError(Exception):
    """A sanitized error category suitable for logs and API responses."""


def erpnext_scope() -> tuple[str, str]:
    site = os.environ.get("ERPNEXT_BASE_URL", "").strip().rstrip("/")
    company = os.environ.get("LINVANTA_ERPNEXT_COMPANY", "").strip()
    try:
        parsed = urlsplit(site)
        valid = (
            parsed.scheme in {"http", "https"} and parsed.hostname
            and not (parsed.username or parsed.password or parsed.query or parsed.fragment)
            and (parsed.scheme == "https" or parsed.hostname in {"127.0.0.1", "localhost", "::1"})
        )
    except ValueError:
        valid = False
    if not valid or not company:
        raise IntegrationError("configuration")
    return site, company


def integration_path(demo_path: Path = DEFAULT_PATH) -> Path:
    path = Path(os.environ.get("LINVANTA_ERP_INVENTORY_DB", str(DEFAULT_STORE))).expanduser().resolve()
    for demo in (DEFAULT_PATH, demo_path):
        if path == demo.resolve() or (path.exists() and demo.exists() and path.samefile(demo)):
            raise IntegrationError("storage_configuration")
    return path
