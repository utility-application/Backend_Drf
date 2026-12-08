from decimal import Decimal

from django.core.management.base import BaseCommand

from apps.data.models import DataPlan
from apps.data.providers import DATA_SERVICE_IDS
from apps.vtpass import client


class Command(BaseCommand):
    help = "Pull data plans from VTpass. New plans are created INACTIVE so you can set prices first."

    def handle(self, *args, **options):
        for network, service_id in DATA_SERVICE_IDS.items():
            data = client.call("GET", "service-variations", params={"serviceID": service_id})
            content = data.get("content") if data else None
            variations = content.get("variations") if isinstance(content, dict) else None
            if not variations:
                self.stderr.write(
                    f"{network}: nothing returned for '{service_id}'. Check the service ID and your keys."
                )
                continue

            seen, created = set(), 0
            for item in variations:
                code = item.get("variation_code")
                if not code or code in seen or item.get("fixedPrice") != "Yes":
                    continue
                price = int(Decimal(str(item["variation_amount"])) * 100)
                if price <= 0:
                    continue
                seen.add(code)
                _, was_created = DataPlan.objects.get_or_create(
                    network=network,
                    provider_code=code,
                    defaults={"name": item.get("name", code), "price": price, "is_active": False},
                )
                created += was_created
            self.stdout.write(f"{network}: {len(seen)} plans at VTpass, {created} new (inactive).")