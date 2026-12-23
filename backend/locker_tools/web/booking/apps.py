from django.apps import AppConfig


class BookingConfig(AppConfig):
    name = "locker_tools.web.booking"
    label = "booking"

    def ready(self) -> None:
        from .payments import require_payment_settings

        require_payment_settings()
