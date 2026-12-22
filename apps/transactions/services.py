import logging
from dataclasses import dataclass, field

from django.db import transaction as db_transaction

from apps.wallets.services import (
    InsufficientFunds,
    WalletFrozen,
    credit_wallet,
    debit_wallet,
)

from .models import Transaction

logger = logging.getLogger(__name__)


OK = "success"
REJECTED = "failed"  
UNKNOWN = "unknown"  

@dataclass
class ProviderResult:
    status: str
    reference: str = ""
    message: str = ""
    
    extra: dict = field(default_factory=dict)


class IdempotencyConflict(Exception): pass
    


def _update(txn, **fields):
    for name, value in fields.items():
        setattr(txn, name, value)
    txn.save(update_fields=[*fields, "updated_at"])


def settle(txn_id, result):
    
    with db_transaction.atomic():
        
        txn = Transaction.objects.select_for_update().get(pk=txn_id)
        if txn.status != Transaction.Status.PROCESSING:
            return txn

        if result.status == OK:
            _update(
                txn,
                status=Transaction.Status.SUCCESS,
                provider_reference=result.reference,
                status_message="",
                metadata={**txn.metadata, **result.extra},
            )
        elif result.status == REJECTED:
            credit_wallet(
                txn.wallet_id,
                txn.amount,
                f"{txn.id}:refund",
                f"Refund for failed {txn.type}",
            )
            _update(
                txn, status=Transaction.Status.FAILED, status_message=result.message
            )
        else:
            
            _update(txn, status_message=result.message)

        return txn


def expire_pending(txn_id):
    with db_transaction.atomic():
        txn = Transaction.objects.select_for_update().get(pk=txn_id)
        if txn.status != Transaction.Status.PENDING:
            return txn
        _update(
            txn,
            status=Transaction.Status.FAILED,
            status_message="Purchase was interrupted before your wallet was charged.",
        )
        return txn


def process_purchase(
    *,
    user,
    type,
    amount,
    idempotency_key,
    recipient,
    provider_name,
    provider_call,
    metadata=None,
):
    wallet = user.wallet


    txn, created = Transaction.objects.get_or_create(
        user=user,
        idempotency_key=idempotency_key,
        defaults={
            "wallet": wallet,
            "type": type,
            "amount": amount,
            "recipient": recipient,
            "provider": provider_name,
            "metadata": metadata or {},
        },
    )

    if not created:
        if (txn.type, txn.amount, txn.recipient) != (type, amount, recipient):
            raise IdempotencyConflict(
                "This idempotency key was already used for a different purchase."
            )
        return txn  

    
    try:
        with db_transaction.atomic():
            locked = Transaction.objects.select_for_update().get(pk=txn.pk)
            if locked.status != Transaction.Status.PENDING:
                return locked
            debit_wallet(
                wallet.id, amount, f"{txn.id}:debit", f"{type} purchase for {recipient}"
            )
            _update(locked, status=Transaction.Status.PROCESSING)
    except (InsufficientFunds, WalletFrozen) as exc:
        _update(txn, status=Transaction.Status.FAILED, status_message=str(exc))
        return txn
    txn = locked

    
    try:
        result = provider_call(txn)
    except Exception:
        logger.exception("Provider call crashed for %s", txn.id)
        result = ProviderResult(UNKNOWN, message="Provider error.")

    
    return settle(txn.id, result)
