from django.core.management.base import BaseCommand, CommandError

from ....apps import code_systems
from ...models import Locker


class Command(BaseCommand):
    help = "Refuse to serve when existing lockers reference unavailable code systems."

    def handle(self, *args: object, **options: object) -> None:
        keys = set(Locker.objects.exclude(code_system="").order_by().values_list("code_system", flat=True).distinct())
        registry = code_systems()
        if missing := sorted(key for key in keys if key not in registry):
            raise CommandError(f"Unavailable code systems assigned to lockers: {', '.join(missing)}.")
