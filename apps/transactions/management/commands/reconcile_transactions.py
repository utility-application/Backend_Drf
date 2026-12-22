from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.transactions.models import Transaction
from apps.transactions.reconciliation import reconcile_one
from apps.transactions.services import expire_pending

GIVE_UP_AFTER = timedelta(hours=24)


class Command(BaseCommand):
    help = "Settle transactions stuck in 'processing' by asking the provider what happened."

    def add_arguments(self, parser):
        parser.add_argument(
            "--min-age",
            type=int,
            default=5,
            help="Only touch transactions idle for at least this many minutes (default 5).",
        )

    def handle(self, *args, **options):
        cutoff = timezone.now() - timedelta(minutes=options["min_age"])

        abandoned = Transaction.objects.filter(
            status=Transaction.Status.PENDING, updated_at__lte=cutoff
        ).values_list("pk", flat=True)
        expired = sum(
            expire_pending(pk).status == Transaction.Status.FAILED for pk in list(abandoned)
        )
        stuck = list(
            Transaction.objects.filter(
                status=Transaction.Status.PROCESSING, updated_at__lte=cutoff
            )
        )

        counts = {"success": 0, "failed": 0, "processing": 0}
        for txn in stuck:
            settled = reconcile_one(txn)
            counts[settled.status] = counts.get(settled.status, 0) + 1

            still_stuck = settled.status == Transaction.Status.PROCESSING
            if still_stuck and timezone.now() - settled.created_at > GIVE_UP_AFTER:
                self.stderr.write(
                    f"NEEDS MANUAL REVIEW: {settled.id} has been processing for over 24 hours."
                )

        self.stdout.write(
            f"Checked {len(stuck)}: {counts['success']} completed, "
            f"{counts['failed']} refunded, {counts['processing']} still unknown. "
            f"Expired {expired} abandoned pending."
        )