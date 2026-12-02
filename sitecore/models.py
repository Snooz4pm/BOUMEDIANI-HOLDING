import uuid
import builtins
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator, MinValueValidator
from django.db import models
from django.utils import timezone
from django.utils.text import slugify


PROPERTY_TYPES = [
    ("apartment", "Apartment"),
    ("villa", "Villa"),
    ("riad", "Riad"),
    ("land", "Land"),
    ("commercial", "Commercial"),
    ("other", "Other"),
]


def property_image_path(instance, filename):
    extension = filename.rsplit(".", 1)[-1].lower()
    return f"properties/{uuid.uuid4().hex}.{extension}"


def validate_image_size(image):
    if image.size > 8 * 1024 * 1024:
        raise ValidationError("Each image must be 8 MB or smaller.")


class Property(models.Model):
    class Availability(models.TextChoices):
        AVAILABLE = "available", "Available"
        UNDER_OFFER = "under_offer", "Under offer"
        SOLD = "sold", "Sold"
        RENTED = "rented", "Rented"

    class Publication(models.TextChoices):
        DRAFT = "draft", "Draft"
        PENDING = "pending_review", "Pending review"
        PUBLISHED = "published", "Published"
        ARCHIVED = "archived", "Archived"

    reference = models.CharField(max_length=24, unique=True, blank=True)
    title = models.CharField(max_length=180)
    slug = models.SlugField(max_length=200, unique=True, blank=True)
    description = models.TextField()
    property_type = models.CharField(max_length=20, choices=PROPERTY_TYPES)
    location = models.CharField(max_length=140)
    price = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0"))],
    )
    price_on_request = models.BooleanField(default=True)
    land_area_sqm = models.PositiveIntegerField(null=True, blank=True)
    built_area_sqm = models.PositiveIntegerField(null=True, blank=True)
    bedrooms = models.PositiveSmallIntegerField(null=True, blank=True)
    bathrooms = models.PositiveSmallIntegerField(null=True, blank=True)
    availability = models.CharField(
        max_length=20, choices=Availability.choices, default=Availability.AVAILABLE
    )
    publication_status = models.CharField(
        max_length=20, choices=Publication.choices, default=Publication.DRAFT
    )
    mandate_signed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        permissions = [("review_property", "Can review owner-submitted properties")]

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = f"BP-{timezone.now():%y%m}-{uuid.uuid4().hex[:8].upper()}"
        if not self.slug:
            base_slug = slugify(self.title)[:180] or "property"
            self.slug = f"{base_slug}-{uuid.uuid4().hex[:6]}"
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.reference} — {self.title}"


class PropertyImage(models.Model):
    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="images")
    image = models.ImageField(
        upload_to=property_image_path,
        validators=[FileExtensionValidator(["jpg", "jpeg", "png", "webp"]), validate_image_size],
    )
    alt_text = models.CharField(max_length=180, blank=True)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "id"]

    def __str__(self):
        return f"Image for {self.property.reference}"


class Lead(models.Model):
    class Category(models.TextChoices):
        BUYER = "buyer", "Buyer"
        SELLER = "seller", "Seller"
        PARTNERSHIP = "partnership", "Partnership"
        GENERAL = "general", "General"
        BUSINESS = "business", "Business services"

    class Status(models.TextChoices):
        NEW = "new", "New"
        CONTACTED = "contacted", "Contacted"
        QUALIFIED = "qualified", "Qualified"
        MEETING = "meeting", "Meeting"
        ACTIVE = "active", "Mandate / active opportunity"
        NEGOTIATION = "negotiation", "Negotiation"
        WON = "closed_won", "Closed won"
        LOST = "closed_lost", "Closed lost"

    reference = models.CharField(max_length=24, unique=True, blank=True)
    contact_name = models.CharField(max_length=180)
    email = models.EmailField()
    phone = models.CharField(max_length=40, blank=True)
    country = models.CharField(max_length=100, blank=True)
    category = models.CharField(max_length=16, choices=Category.choices)
    details = models.JSONField(default=dict, blank=True)
    source = models.CharField(max_length=100, default="website")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.NEW)
    property = models.ForeignKey(
        Property, on_delete=models.SET_NULL, null=True, blank=True, related_name="leads"
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_leads",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = f"BP-L{timezone.now():%y%m}-{uuid.uuid4().hex[:8].upper()}"
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.reference} — {self.contact_name}"


class Activity(models.Model):
    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name="activities")
    activity_type = models.CharField(max_length=40)
    notes = models.TextField()
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.activity_type} — {self.lead.reference}"


class Task(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        IN_PROGRESS = "in_progress", "In progress"
        DONE = "done", "Done"
        CANCELLED = "cancelled", "Cancelled"

    title = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    lead = models.ForeignKey(
        Lead, on_delete=models.CASCADE, null=True, blank=True, related_name="tasks"
    )
    property = models.ForeignKey(
        Property, on_delete=models.CASCADE, null=True, blank=True, related_name="tasks"
    )
    due_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.OPEN)
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_tasks",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["due_at", "-created_at"]

    def __str__(self):
        return self.title


class Partner(models.Model):
    class Status(models.TextChoices):
        PROSPECT = "prospect", "Prospect"
        ACTIVE = "active", "Active"
        INACTIVE = "inactive", "Inactive"

    organisation = models.CharField(max_length=180)
    contact_name = models.CharField(max_length=180, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    partner_type = models.CharField(max_length=80)
    relationship_status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.PROSPECT
    )
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.organisation


class Article(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        ARCHIVED = "archived", "Archived"

    title = models.CharField(max_length=180)
    slug = models.SlugField(max_length=200, unique=True, blank=True)
    language = models.CharField(
        max_length=2, choices=[("en", "English"), ("fr", "French")], default="en"
    )
    summary = models.CharField(max_length=320)
    body = models.TextField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    published_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-published_at", "-created_at"]

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.title)[:180] or "insight"
            self.slug = f"{base_slug}-{uuid.uuid4().hex[:6]}"
        if self.status == self.Status.PUBLISHED and not self.published_at:
            self.published_at = timezone.now()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.title


class FinancialRecord(models.Model):
    title = models.CharField(max_length=180)
    lead = models.ForeignKey(
        Lead, on_delete=models.SET_NULL, null=True, blank=True, related_name="financial_records"
    )
    property = models.ForeignKey(
        Property,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="financial_records",
    )
    proposed_fee = models.DecimalField(
        max_digits=14, decimal_places=2, default=0, validators=[MinValueValidator(Decimal("0"))]
    )
    signed_commission = models.BooleanField(default=False)
    deal_closed = models.BooleanField(default=False)
    revenue_earned = models.DecimalField(
        max_digits=14, decimal_places=2, default=0, validators=[MinValueValidator(Decimal("0"))]
    )
    invoices_issued = models.DecimalField(
        max_digits=14, decimal_places=2, default=0, validators=[MinValueValidator(Decimal("0"))]
    )
    payments_received = models.DecimalField(
        max_digits=14, decimal_places=2, default=0, validators=[MinValueValidator(Decimal("0"))]
    )
    direct_costs = models.DecimalField(
        max_digits=14, decimal_places=2, default=0, validators=[MinValueValidator(Decimal("0"))]
    )
    notes = models.TextField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "financial record"
        verbose_name_plural = "financial records"

    def clean(self):
        super().clean()
        if self.revenue_earned > 0 and not (self.signed_commission and self.deal_closed):
            raise ValidationError(
                {"revenue_earned": "Earned revenue requires a signed commission and a closed deal."}
            )
        if self.payments_received > self.invoices_issued:
            raise ValidationError(
                {"payments_received": "Payments received cannot exceed invoices issued."}
            )

    @builtins.property
    def outstanding_receivable(self):
        return max(self.invoices_issued - self.payments_received, 0)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.title


class SubmissionRateLimit(models.Model):
    key = models.CharField(max_length=80, unique=True)
    window_started_at = models.DateTimeField(default=timezone.now)
    count = models.PositiveSmallIntegerField(default=0)

    def __str__(self):
        return self.key[:12]
