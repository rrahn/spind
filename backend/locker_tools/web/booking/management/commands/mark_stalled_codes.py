from typing import Any

from django.core.management.base import BaseCommand

from ...code_provisioning import mark_stalled_codes


class Command(BaseCommand):
    help = "Turn lock code changes stuck in pending into errors for staff; meant to run every minute."

    def handle(self, *args: Any, **options: Any) -> None:
        self.stdout.write(f"Marked {mark_stalled_codes()} stalled lock code changes as errors.")
