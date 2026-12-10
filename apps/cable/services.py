from apps.transactions.models import Transaction
from apps.transactions.services import IdempotencyConflict, process_purchase

from .models import CablePlan
from .providers import VALID, get_provider


class CardNotVerified(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class PlanUnavailable(Exception):
    pass


class PriceChanged(Exception):
    def __init__(self, amount):
        super().__init__("The price has changed.")
        self.amount = amount


def buy_cable(
    *,
    user,
    provider,
    smartcard_number,
    action,
    plan_id,
    expected_amount,
    idempotency_key,
):
    existing = Transaction.objects.filter(
        user=user, idempotency_key=idempotency_key
    ).first()
    if existing:
        if existing.type != Transaction.Type.CABLE or existing.recipient != smartcard_number:
            raise IdempotencyConflict(
                "This idempotency key was already used for a different purchase."
            )
        return existing

    gateway = get_provider()
    check = gateway.verify(provider, smartcard_number)
    if check.status != VALID:
        raise CardNotVerified(check.status, check.message)

    metadata = {
        "cable_provider": provider,
        "action": action,
        "customer_name": check.customer_name,
        "due_date": check.due_date,
    }

    if action == "renew":
        amount = check.renewal_amount  
        metadata["plan_name"] = check.current_plan
    else:
        plan = CablePlan.objects.filter(
            id=plan_id, provider=provider, is_active=True
        ).first()
        if plan is None:
            raise PlanUnavailable("That bouquet isn’t available any more.")
        amount = plan.price  
        metadata.update(
            plan_id=plan.id, plan_name=plan.name, provider_code=plan.provider_code
        )

    
    if amount != expected_amount:
        raise PriceChanged(amount)

    return process_purchase(
        user=user,
        type=Transaction.Type.CABLE,
        amount=amount,
        idempotency_key=idempotency_key,
        recipient=smartcard_number,
        provider_name=gateway.name,
        provider_call=gateway.purchase,
        metadata=metadata,
    )