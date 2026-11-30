from django.db import transaction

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
        # select_for_update locks this wallet row until the block ends, so two
        # simultaneous requests can't both read the same balance and overspend.
        wallet = Wallet.objects.select_for_update().get(pk=wallet_id)

        # Idempotency: this reference was already processed, so return it unchanged.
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

        wallet.balance = after
        wallet.save(update_fields=["balance", "updated_at"])

        return LedgerEntry.objects.create(
            wallet=wallet,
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