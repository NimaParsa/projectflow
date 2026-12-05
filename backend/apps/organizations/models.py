from django.db import models

from apps.core.models import SoftDeleteModel, TimeStampedModel, UUIDModel


class CompanyType(models.TextChoices):
    OWNER = "owner", "Owner"
    PMC = "pmc", "PMC"
    CONSULTANT = "consultant", "Consultant"
    EPC_CONTRACTOR = "epc_contractor", "EPC Contractor"
    SUBCONTRACTOR = "subcontractor", "Subcontractor"
    SUPPLIER = "supplier", "Supplier"
    VENDOR = "vendor", "Vendor"
    OTHER = "other", "Other"


class Company(UUIDModel, TimeStampedModel, SoftDeleteModel):
    """Independent of any project; its role in a project is defined by projects.ProjectCompany."""

    name = models.CharField(max_length=255)
    legal_name = models.CharField(max_length=255, blank=True)
    company_code = models.CharField(max_length=32)
    company_type = models.CharField(max_length=32, choices=CompanyType.choices, default=CompanyType.OTHER)
    country = models.CharField(max_length=64, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=32, blank=True)
    address = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        verbose_name_plural = "companies"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["company_code", "live_marker"], name="uniq_company_code_alive"),
        ]

    def __str__(self):
        return f"{self.company_code} - {self.name}"
