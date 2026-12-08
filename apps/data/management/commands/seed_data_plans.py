from django.core.management.base import BaseCommand

from apps.data.models import DataPlan


PLANS = [
    ("mtn", "500MB - 30 days", 15000, "mtn-500mb"),
    ("mtn", "1GB - 30 days", 28000, "mtn-1gb"),
    ("mtn", "2GB - 30 days", 55000, "mtn-2gb"),
    ("airtel", "1GB - 30 days", 30000, "airtel-1gb"),
    ("airtel", "2GB - 30 days", 58000, "airtel-2gb"),
    ("glo", "1GB - 30 days", 26000, "glo-1gb"),
]


class Command(BaseCommand):
    help = "Create fake starter plans for MOCK mode. Safe to run again."

    def handle(self, *args, **options):
        created = 0
        for network, name, price, code in PLANS:
            _, was_created = DataPlan.objects.get_or_create(
                network=network,
                provider_code=code,
                defaults={"name": name, "price": price},
            )
            created += was_created
        self.stdout.write(f"Created {created} new plans ({len(PLANS) - created} already existed).")