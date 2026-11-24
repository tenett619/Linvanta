import logging
import os

from .adapter import fetch_inventory
from .config import IntegrationError, erpnext_scope, integration_path
from .frappe import FrappeClient
from .storage import SnapshotStore

logger = logging.getLogger(__name__)


def synchronize(store, client, company):
    run_id = store.start(client.site, company)
    try:
        store.publish(run_id, fetch_inventory(client, company))
    except BaseException as error:
        category = (
            error.args[0] if isinstance(error, IntegrationError)
            else "interrupted" if isinstance(error, (KeyboardInterrupt, SystemExit))
            else "unexpected"
        )
        try:
            store.fail(run_id, category)
        except IntegrationError:
            logger.error("Could not update inventory sync run %d", run_id)
        if category == "unexpected":
            raise IntegrationError(category) from None
        raise
    logger.info("Published inventory snapshot %d", run_id)
    return run_id


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        site, company = erpnext_scope()
        client = FrappeClient(site, os.getenv("ERPNEXT_API_KEY"), os.getenv("ERPNEXT_API_SECRET"))
        synchronize(SnapshotStore(integration_path()), client, company)
    except IntegrationError as error:
        logger.error("Inventory sync failed (%s)", error)
        return 1
    except KeyboardInterrupt:
        logger.error("Inventory sync interrupted")
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
