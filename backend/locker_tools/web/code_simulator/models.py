from django.db import models


class SimulatedLock(models.Model):
    lock_ref = models.CharField(primary_key=True, max_length=100)
    encrypted_code = models.TextField()
    generation = models.PositiveIntegerField(default=0)
