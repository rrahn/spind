class UnknownFakeCheckout(LookupError):
    """The fake provider has no such checkout, for example because the backend restarted since it was created."""
