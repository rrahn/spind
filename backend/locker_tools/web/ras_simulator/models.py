from django.db import models


class SimulatedLock(models.Model):
    lock_id = models.CharField(primary_key=True, max_length=80)
    encrypted_code = models.TextField(null=True)
    version = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "ras_simulator_lock"
