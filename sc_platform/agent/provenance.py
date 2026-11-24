"""Turn-scoped snapshot provenance and compatibility checks."""

from datetime import datetime, timedelta, timezone

STALE_AFTER = timedelta(hours=24)


def provenance(source, company, snapshot_id, extracted_at, currency, is_latest, filters):
    timestamp = datetime.fromisoformat(extracted_at)
    age = max(0, int((datetime.now(timezone.utc) - timestamp).total_seconds()))
    return {
        "source": source, "company": company, "snapshot_id": snapshot_id, "extracted_at": extracted_at,
        "currency": currency, "filters": filters, "age_seconds": age, "is_latest": is_latest,
        "stale": not is_latest or age >= STALE_AFTER.total_seconds(),
    }


def warnings_for(sources):
    warnings = []
    for source in sources:
        if source.get("stale"):
            warning = f"{source['source'].replace('_', ' ')} snapshot {source['snapshot_id']} is historical or at least 24 hours old."
            if warning not in warnings:
                warnings.append(warning)
    snapshots = {(s["source"], s["snapshot_id"], s["extracted_at"]) for s in sources}
    if len(snapshots) > 1:
        warnings.append("These sources use different snapshots or extraction times. Read the results separately, especially when comparing financial values.")
    if len({s.get("company") for s in sources}) > 1:
        warnings.append("The results cover different companies. Financial figures are shown separately.")
    if len({s.get("currency") for s in sources}) > 1:
        warnings.append("The results use different currencies. Financial figures are shown separately.")
    return warnings
