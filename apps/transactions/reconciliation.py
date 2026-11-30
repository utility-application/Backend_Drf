import logging

from .models import Transaction
from .services import UNKNOWN, ProviderResult, settle

logger = logging.getLogger(__name__)


def ask_provider(txn):
    
    
    if txn.type == Transaction.Type.AIRTIME:
        from apps.airtime.providers import get_provider

        try:
            return get_provider().query(txn)
        except Exception:
            logger.exception("Provider query crashed for %s", txn.id)
            return ProviderResult(UNKNOWN, message="Could not reach the provider.")

    
    return ProviderResult(UNKNOWN, message="No reconciler for this type yet.")


def reconcile_one(txn):
    return settle(txn.id, ask_provider(txn))