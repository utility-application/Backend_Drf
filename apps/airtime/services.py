from apps.transactions.models import Transaction
from apps.transactions.services import process_purchase

from .providers import get_provider


def buy_airtime(*, user, network, phone_number, amount, idempotency_key):
    provider = get_provider()
    return process_purchase(
        user=user,
        type=Transaction.Type.AIRTIME,
        amount=amount,
        idempotency_key=idempotency_key,
        recipient=phone_number,
        provider_name=provider.name,
        provider_call=provider.purchase,
        metadata={"network": network},
    )