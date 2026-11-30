from django.db import transaction as db_transaction

from apps.transactions.models import Transaction
from apps.wallets.services import credit_wallet

from .models import FundingRequest


def confirm_funding(*, reference, status, amount, provider_reference=""):
    with db_transaction.atomic():
        funding = FundingRequest.objects.select_for_update().get(pk=reference)

        if funding.status != FundingRequest.Status.PENDING:
            return funding


        if status not in ("success", "failed"):
            return funding

        funding.provider_reference = provider_reference

        if status == "failed":
            funding.status = FundingRequest.Status.FAILED
            funding.status_message = "Payment failed at the provider."
        elif amount != funding.amount:
            funding.status = FundingRequest.Status.REVIEW
            funding.status_message = (
                f"Amount mismatch: expected {funding.amount}, provider reported {amount}."
            )
        else:
            credit_wallet(
                funding.wallet_id,
                funding.amount,
                f"{funding.id}:credit",
                "Wallet funding",
            )
            funding.status = FundingRequest.Status.SUCCESS
            Transaction.objects.get_or_create(
                user=funding.user,
                idempotency_key=funding.id,
                defaults={
                    "wallet": funding.wallet,
                    "type": Transaction.Type.FUNDING,
                    "status": Transaction.Status.SUCCESS,
                    "amount": funding.amount,
                    "provider": funding.provider,
                    "provider_reference": provider_reference,
                },
            )

        funding.save()
        return funding