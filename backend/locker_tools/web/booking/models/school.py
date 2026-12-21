from django.db import models

from ..class_systems import CLASS_SYSTEM_CHOICES, DEFAULT_CLASS_SYSTEM
from .identified_model import IdentifiedModel


class School(IdentifiedModel):
    name = models.CharField(max_length=120)
    slug = models.SlugField(unique=True)
    # The counting system that reads, validates and promotes the school's class labels.
    class_system = models.CharField(max_length=30, choices=CLASS_SYSTEM_CHOICES, default=DEFAULT_CLASS_SYSTEM)
