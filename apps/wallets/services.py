from django.db import transaction
from django.db.models import Max

from apps.ledger.models import LedgerEntry

from .models import Wallet


class WalletError(Exception):
    pass


class InsufficientFunds(WalletError):
    pass


class WalletFrozen(WalletError):
    pass


def _apply(wallet_id, amount, direction, reference, description=""):
    if not isinstance(amount, int) or amount <= 0:
        raise ValueError("Amount must be a positive whole number of kobo.")

    with transaction.atomic():
        
        wallet = Wallet.objects.select_for_update().get(pk=wallet_id)

        
        existing = LedgerEntry.objects.filter(wallet=wallet, reference=reference).first()
        if existing:
            return existing

        before = wallet.balance

        if direction == LedgerEntry.Direction.DEBIT:
            if wallet.status != Wallet.Status.ACTIVE:
                raise WalletFrozen("This wallet is frozen.")
            if before < amount:
                raise InsufficientFunds("Insufficient balance.")
            after = before - amount
        else:
            after = before + amount

        
        last = LedgerEntry.objects.filter(wallet=wallet).aggregate(m=Max("sequence"))["m"] or 0

        wallet.balance = after
        wallet.save(update_fields=["balance", "updated_at"])

        return LedgerEntry.objects.create(
            wallet=wallet,
            sequence=last + 1,
            direction=direction,
            amount=amount,
            balance_before=before,
            balance_after=after,
            reference=reference,
            description=description,
        )


def credit_wallet(wallet_id, amount, reference, description=""):
    return _apply(wallet_id, amount, LedgerEntry.Direction.CREDIT, reference, description)


def debit_wallet(wallet_id, amount, reference, description=""):
    return _apply(wallet_id, amount, LedgerEntry.Direction.DEBIT, reference, description)