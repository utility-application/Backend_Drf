from decimal import Decimal, InvalidOperation

from django.core.management.base import BaseCommand

from apps.cable.models import CablePlan
from apps.vtpass import client


def to_kobo(value):
    try:
        return int(Decimal(str(value)) * 100)
    except (InvalidOperation, TypeError, ValueError):
        return 0


class Command(BaseCommand):
    help = "Pull TV bouquets from VTpass, update prices, and add new bouquets."

    def add_arguments(self, parser):
        parser.add_argument(
            "--activate", action="store_true", help="Make new bouquets visible straight away."
        )

    def handle(self, *args, **options):
        for provider in CablePlan.Provider.values:
            data = client.call("GET", "service-variations", params={"serviceID": provider})
            content = data.get("content") if data else None
            variations = content.get("variations") if isinstance(content, dict) else None
            if not variations:
                self.stderr.write(
                    f"{provider}: nothing returned. Check the service ID and your keys."
                )
                continue

            seen, created, updated = set(), 0, 0
            for item in variations:
                code = item.get("variation_code")
                price = to_kobo(item.get("variation_amount"))
                if not code or code in seen or price <= 0:
                    continue
                seen.add(code)
                plan, was_created = CablePlan.objects.get_or_create(
                    provider=provider,
                    provider_code=code,
                    defaults={
                        "name": item.get("name", code),
                        "price": price,
                        "is_active": options["activate"],
                    },
                )
                if was_created:
                    created += 1
                elif plan.price != price:
                    plan.price = price
                    plan.save(update_fields=["price", "updated_at"])
                    updated += 1

            retired = (
                CablePlan.objects.filter(provider=provider, is_active=True)
                .exclude(provider_code__in=seen)
                .update(is_active=False)
            )
            self.stdout.write(
                f"{provider}: {len(seen)} at VTpass, {created} new, "
                f"{updated} repriced, {retired} retired."
            )
