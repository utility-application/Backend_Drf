from apps.transactions.models import Transaction
from apps.transactions.services import process_purchase

from .providers import VALID, get_provider


class MeterNotVerified(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def buy_electricity(*, user, disco, meter_number, meter_type, amount, idempotency_key):
    provider = get_provider()
    metadata = {"disco": disco, "meter_type": meter_type}

    is_retry = Transaction.objects.filter(
        user=user, idempotency_key=idempotency_key
    ).exists()

    if not is_retry:
        check = provider.verify(disco, meter_number, meter_type)
        if check.status != VALID:
            raise MeterNotVerified(check.status, check.message)
        metadata.update(customer_name=check.customer_name, address=check.address)

    return process_purchase(
        user=user,
        type=Transaction.Type.ELECTRICITY,
        amount=amount,
        idempotency_key=idempotency_key,
        recipient=meter_number,
        provider_name=provider.name,
        provider_call=provider.purchase,
        metadata=metadata,
    )