"""Register application records with Django administration."""

from django.contrib import admin

from .models import (
    Branch,
    HardwareType,
    Machine,
    MachineIssue,
    Region,
)

admin.site.register(Region)
admin.site.register(Branch)
admin.site.register(HardwareType)
admin.site.register(Machine)
admin.site.register(MachineIssue)
