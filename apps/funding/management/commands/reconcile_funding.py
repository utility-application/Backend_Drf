from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.funding.gateways import get_gateway
from apps.funding.models import FundingRequest
from apps.funding.services import confirm_funding


class Command(BaseCommand):
    help = "Ask the payment gateway about funding requests stuck at pending."

    def add_arguments(self, parser):
        parser.add_argument("--min-age", type=int, default=10)

    def handle(self, *args, **options):
        gateway = get_gateway()
        if not hasattr(gateway, "verify"):
            self.stdout.write("This gateway cannot verify payments.")
            return

        cutoff = timezone.now() - timedelta(minutes=options["min_age"])
        stuck = FundingRequest.objects.filter(
            status=FundingRequest.Status.PENDING,
            provider=gateway.name,
            created_at__lt=cutoff,
        )

        settled = 0
        for funding in stuck.iterator():
            event = gateway.verify(funding)
            if event is None:
                continue
            confirm_funding(
                reference=event.reference,
                status=event.status,
                amount=event.amount,
                provider_reference=event.provider_reference,
            )
            settled += 1

        self.stdout.write(f"Settled {settled} funding request(s).")
