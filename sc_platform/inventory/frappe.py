import json
import re
from decimal import Decimal
from urllib.parse import quote

import requests

from .config import IntegrationError


class FrappeClient:
    def __init__(self, site, key, secret, *, session=None, timeout=15, page_size=100):
        if not key or not secret or not re.fullmatch(r"[A-Za-z0-9_-]+", key) or not re.fullmatch(r"[A-Za-z0-9_-]+", secret):
            raise IntegrationError("credentials_missing_or_invalid")
        self.site = site
        self.session = session if session is not None else requests.Session()
        self.headers = {"Authorization": f"token {key}:{secret}", "Accept": "application/json"}
        self.timeout = timeout
        self.page_size = page_size

    def _get(self, doctype, name=None, params=None):
        path = quote(doctype, safe="")
        if name is not None:
            path += "/" + quote(name, safe="")
        try:
            response = self.session.get(
                f"{self.site}/api/resource/{path}", params=params,
                headers=self.headers, timeout=self.timeout, allow_redirects=False,
            )
        except requests.Timeout:
            raise IntegrationError("upstream_timeout") from None
        except requests.RequestException:
            raise IntegrationError("upstream_connection") from None

        status = response.status_code
        errors = {401: "authentication", 403: "permission", 429: "rate_limit"}
        if status != 200:
            raise IntegrationError(errors.get(status, "upstream_http"))
        try:
            return response.json(parse_float=Decimal)["data"]
        except (KeyError, TypeError, ValueError):
            raise IntegrationError("invalid_response") from None

    def list(self, doctype, fields, filters=None):
        offset = 0
        seen = set()
        while True:
            page = self._get(doctype, params={
                "fields": json.dumps(fields), "filters": json.dumps(filters or {}),
                "order_by": "name asc", "limit_start": offset, "limit_page_length": self.page_size,
            })
            if not isinstance(page, list) or len(page) > self.page_size:
                raise IntegrationError("invalid_response")
            if not page:
                return
            for row in page:
                name = row.get("name") if isinstance(row, dict) else None
                if not isinstance(name, str) or not name or name in seen:
                    raise IntegrationError("invalid_page")
                seen.add(name)
                yield row
            offset += len(page)

    def document(self, doctype, name):
        row = self._get(doctype, name=name)
        if not isinstance(row, dict) or row.get("name") != name:
            raise IntegrationError("invalid_response")
        return row
