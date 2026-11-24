"""Build the independent ERPNext DuckDB dataset using the Audit Reader."""

import argparse
from datetime import datetime, timezone
import json
import logging
import os

from dotenv import load_dotenv

from ..inventory.config import IntegrationError, erpnext_scope
from ..inventory.frappe import FrappeClient
from .extract import ExtractionError, extract
from .load import OUTPUT, publish
from .transform import QualityError, transform

LOG = logging.getLogger(__name__)


def rebuild(client, user, company, path, *, verify_lab=False):
    started = datetime.now(timezone.utc)
    documents = extract(client, user, company)
    finished = datetime.now(timezone.utc)
    tables, counts, checks = transform(documents, company, verify_lab=verify_lab)
    snapshot_id, published = publish(path, site=client.site, company=company, started=started,
                                     finished=finished, tables=tables, counts=counts, checks=checks)
    return {
        "snapshot_id": snapshot_id, "published": published, "extracted_at": finished.isoformat(),
        "extraction_seconds": (finished-started).total_seconds(),
        "counts": {dt: {"extracted": values[0], "loaded": values[1]} for dt, values in counts.items()},
        "checks": checks,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-lab", action="store_true", help="Require the reconciled Phase 5B lab baseline")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    load_dotenv(OUTPUT.parents[2] / ".env")
    try:
        site, company = erpnext_scope()
        user = os.environ.get("LNV_ERP_AUDIT_USER")
        if not user or user in ("Administrator", "Guest", os.getenv("LNV_ERP_OPERATOR_USER")):
            raise ExtractionError("Dedicated Audit Reader configuration is required")
        if args.verify_lab and company != "Linvanta Test Company":
            raise QualityError("Lab baseline is for Linvanta Test Company")
        if OUTPUT.is_symlink() or OUTPUT.parent.is_symlink() or (OUTPUT.exists() and OUTPUT.stat().st_nlink != 1):
            raise QualityError("Unsafe analytics destination")
        client = FrappeClient(site, os.getenv("LNV_ERP_AUDIT_API_KEY"), os.getenv("LNV_ERP_AUDIT_API_SECRET"))
        with client.session:
            client.session.trust_env = False
            summary = rebuild(client, user, company, OUTPUT, verify_lab=args.verify_lab)
        LOG.info("%s", json.dumps({"event": "erpnext_analytics_complete", **summary}, sort_keys=True))
        return 0
    except (IntegrationError, ExtractionError, QualityError) as exc:
        LOG.error("%s", json.dumps({"event": "erpnext_analytics_failed", "reason": str(exc)}))
    except KeyboardInterrupt:
        LOG.error('{"event":"erpnext_analytics_interrupted"}')
        return 130
    except Exception as exc:
        LOG.error("%s", json.dumps({"event": "erpnext_analytics_failed", "error_type": type(exc).__name__}))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
