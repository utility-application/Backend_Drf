from apps.transactions.models import Transaction
from apps.transactions.services import process_purchase

from .providers import get_provider


def buy_data(*, user, plan, phone_number, idempotency_key):
    provider = get_provider()
    return process_purchase(
        user=user,
        type=Transaction.Type.DATA,
        amount=plan.price,  
        idempotency_key=idempotency_key,
        recipient=phone_number,
        provider_name=provider.name,
        provider_call=provider.purchase,
        metadata={
            "plan_id": plan.id,
            "plan_name": plan.name,
            "network": plan.network,
            "provider_code": plan.provider_code,
        },
    )