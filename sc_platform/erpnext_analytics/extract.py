"""Extract and recheck a company-scoped ERPNext REST snapshot."""

import json

import requests

from ..inventory.config import IntegrationError
from ..inventory.frappe import FrappeClient

COMPANY_SCOPED = (
    "Warehouse", "Account", "Purchase Order", "Purchase Receipt",
    "Stock Entry", "Stock Ledger Entry", "Bin", "GL Entry",
)
SHARED = ("Supplier", "Item", "Item Group", "Supplier Group", "UOM")


class ExtractionError(Exception):
    """A diagnostic that is safe to emit without the upstream response."""


def method(client, name, **params):
    try:
        response = client.session.get(
            f"{client.site}/api/method/{name}", params=params, headers=client.headers,
            timeout=client.timeout, allow_redirects=False,
        )
    except requests.RequestException:
        raise ExtractionError(f"{name}: connection failed") from None
    if response.status_code != 200:
        raise ExtractionError(f"{name}: HTTP {response.status_code}")
    try:
        return response.json()["message"]
    except (KeyError, TypeError, ValueError):
        raise ExtractionError(f"{name}: invalid response") from None


def inventory(client, doctype, filters):
    try:
        count = method(client, "frappe.client.get_count", doctype=doctype, filters=json.dumps(filters))
        rows = list(client.list(doctype, ["name", "modified"], filters))
        manifest = {row["name"]: row.get("modified") for row in rows}
    except (IntegrationError, ExtractionError) as exc:
        category = "HTTP 403 (Read required)" if str(exc) == "permission" else str(exc)
        raise ExtractionError(f"{doctype} list/count: {category}") from None
    if type(count) is not int or len(rows) != count or len(manifest) != count:
        raise ExtractionError(f"{doctype}: count and unique paginated names disagree")
    if any(not isinstance(value, str) or not value for value in manifest.values()):
        raise ExtractionError(f"{doctype}: missing modification timestamp")
    return manifest


def extract(client: FrappeClient, user: str, company: str):
    if method(client, "frappe.auth.get_logged_user") != user:
        raise ExtractionError("Configured Audit Reader identity does not match the token")
    filters = {"Company": {"name": company}}
    filters.update({doctype: {"company": company} for doctype in COMPANY_SCOPED})
    filters.update({doctype: {} for doctype in SHARED})
    manifests = {dt: inventory(client, dt, scope) for dt, scope in filters.items()}
    if set(manifests["Company"]) != {company}:
        raise ExtractionError("Configured Company is missing or inaccessible")
    documents = {}
    for dt, manifest in manifests.items():
        rows = documents[dt] = []
        for name, modified in manifest.items():
            try:
                row = client.document(dt, name)
            except IntegrationError as exc:
                category = "HTTP 403 (Read required)" if str(exc) == "permission" else str(exc)
                raise ExtractionError(f"{dt} document GET: {category}") from None
            if row.get("modified") != modified:
                raise ExtractionError(f"{dt}: source changed during extraction")
            rows.append(row)
    for dt, scope in filters.items():
        if inventory(client, dt, scope) != manifests[dt]:
            raise ExtractionError(f"{dt}: source changed during extraction")
    return documents
