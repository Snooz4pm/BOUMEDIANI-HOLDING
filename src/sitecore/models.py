from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator


PROPERTY_TYPES = [
    ("apartment", "Apartment"),
    ("villa", "Villa"),
    ("riad", "Riad"),
    ("land", "Land"),
    ("commercial", "Commercial"),
    ("other", "Other"),
]


class Property:
    class Availability:
        AVAILABLE = "available"
        UNDER_OFFER = "under_offer"
        SOLD = "sold"
        RENTED = "rented"

        choices = [
            (AVAILABLE, "Available"),
            (UNDER_OFFER, "Under offer"),
            (SOLD, "Sold"),
            (RENTED, "Rented"),
        ]

    class Publication:
        DRAFT = "draft"
        PENDING = "pending_review"
        PUBLISHED = "published"
        ARCHIVED = "archived"

    def __init__(self, *, id="", images=None, **values):
        self.id = id
        self.images = list(images or [])
        self.reference = values.get("reference", "")
        self.title = values.get("title", "")
        self.slug = values.get("slug", "")
        self.description = values.get("description", "")
        self.property_type = values.get("property_type", "other")
        self.location = values.get("location", "")
        price = values.get("price")
        self.price = Decimal(str(price)) if price not in (None, "") else None
        self.price_on_request = bool(values.get("price_on_request", True))
        self.land_area_sqm = values.get("land_area_sqm")
        self.built_area_sqm = values.get("built_area_sqm")
        self.bedrooms = values.get("bedrooms")
        self.bathrooms = values.get("bathrooms")
        self.availability = values.get("availability", self.Availability.AVAILABLE)
        self.publication_status = values.get("publication_status", self.Publication.DRAFT)
        self.mandate_signed = bool(values.get("mandate_signed", False))
        self.created_at = _date(values.get("created_at"))
        self.updated_at = _date(values.get("updated_at"))

    def get_property_type_display(self):
        return dict(PROPERTY_TYPES).get(self.property_type, self.property_type)

    def get_availability_display(self):
        return dict(self.Availability.choices).get(self.availability, self.availability)

    def __str__(self):
        return f"{self.reference} — {self.title}"


@dataclass
class PropertyImage:
    id: str
    property_id: str
    file_id: str
    file_name: str
    alt_text: str = ""
    sort_order: int = 0

    @property
    def image(self):
        return self

    @property
    def name(self):
        return self.file_name

    def __str__(self):
        return f"Image for property {self.property_id}"


class Lead:
    class Category:
        BUYER = "buyer"
        SELLER = "seller"
        PARTNERSHIP = "partnership"
        GENERAL = "general"
        BUSINESS = "business"
        PRIVATE_CLIENT = "private_client"
        COMMERCIAL_COORDINATION = "commercial_coordination"

        choices = [
            (BUYER, "Buyer"),
            (SELLER, "Seller"),
            (PARTNERSHIP, "Partnership"),
            (GENERAL, "General"),
            (BUSINESS, "Business services"),
            (PRIVATE_CLIENT, "Private client services"),
            (COMMERCIAL_COORDINATION, "Commercial coordination"),
        ]

    class Status:
        NEW = "new"
        CONTACTED = "contacted"
        QUALIFIED = "qualified"
        MEETING = "meeting"
        ACTIVE = "active"
        NEGOTIATION = "negotiation"
        WON = "closed_won"
        LOST = "closed_lost"

        choices = [
            (NEW, "New"),
            (CONTACTED, "Contacted"),
            (QUALIFIED, "Qualified"),
            (MEETING, "Meeting"),
            (ACTIVE, "Mandate / active opportunity"),
            (NEGOTIATION, "Negotiation"),
            (WON, "Closed won"),
            (LOST, "Closed lost"),
        ]

    def __init__(self, *, id="", **values):
        self.id = id
        self.reference = values.get("reference", "")
        self.contact_name = values.get("contact_name", "")
        self.email = values.get("email", "")
        self.phone = values.get("phone", "")
        self.country = values.get("country", "")
        self.category = values.get("category", self.Category.GENERAL)
        self.details = values.get("details", {})
        self.source = values.get("source", "website")
        self.status = values.get("status", self.Status.NEW)
        self.property_id = values.get("property_id")
        self.assigned_to = values.get("assigned_to")
        self.created_at = _date(values.get("created_at"))
        self.updated_at = _date(values.get("updated_at"))

    def get_category_display(self):
        return dict(self.Category.choices).get(self.category, self.category)

    def __str__(self):
        return f"{self.reference} — {self.contact_name}"


@dataclass
class Activity:
    id: str
    lead_id: str
    activity_type: str
    notes: str
    created_by: str = ""
    created_at: datetime | None = None


class Task:
    class Status:
        OPEN = "open"
        IN_PROGRESS = "in_progress"
        DONE = "done"
        CANCELLED = "cancelled"

    def __init__(self, *, id="", **values):
        self.id = id
        self.title = values.get("title", "")
        self.description = values.get("description", "")
        self.lead_id = values.get("lead_id")
        self.property_id = values.get("property_id")
        self.due_at = _date(values.get("due_at"))
        self.status = values.get("status", self.Status.OPEN)
        self.assigned_to = values.get("assigned_to")
        self.created_at = _date(values.get("created_at"))

    def __str__(self):
        return self.title


class Partner:
    class Status:
        PROSPECT = "prospect"
        ACTIVE = "active"
        INACTIVE = "inactive"

    def __init__(self, *, id="", **values):
        self.id = id
        self.organisation = values.get("organisation", "")
        self.contact_name = values.get("contact_name", "")
        self.email = values.get("email", "")
        self.phone = values.get("phone", "")
        self.partner_type = values.get("partner_type", "")
        self.relationship_status = values.get("relationship_status", self.Status.PROSPECT)
        self.notes = values.get("notes", "")
        self.created_at = _date(values.get("created_at"))

    def __str__(self):
        return self.organisation


class Article:
    class Status:
        DRAFT = "draft"
        PUBLISHED = "published"
        ARCHIVED = "archived"

    def __init__(self, *, id="", **values):
        self.id = id
        self.title = values.get("title", "")
        self.slug = values.get("slug", "")
        self.language = values.get("language", "en")
        self.summary = values.get("summary", "")
        self.body = values.get("body", "")
        self.status = values.get("status", self.Status.DRAFT)
        self.published_at = _date(values.get("published_at"))
        self.created_at = _date(values.get("created_at"))

    def __str__(self):
        return self.title


class FinancialRecord:
    def __init__(self, *, id="", **values):
        self.id = id
        self.title = values.get("title", "")
        self.lead_id = values.get("lead_id")
        self.property_id = values.get("property_id")
        self.proposed_fee = _decimal(values.get("proposed_fee", 0))
        self.signed_commission = bool(values.get("signed_commission", False))
        self.deal_closed = bool(values.get("deal_closed", False))
        self.revenue_earned = _decimal(values.get("revenue_earned", 0))
        self.invoices_issued = _decimal(values.get("invoices_issued", 0))
        self.payments_received = _decimal(values.get("payments_received", 0))
        self.direct_costs = _decimal(values.get("direct_costs", 0))
        self.notes = values.get("notes", "")
        self.updated_at = _date(values.get("updated_at"))

    def clean(self):
        if self.revenue_earned > 0 and not (self.signed_commission and self.deal_closed):
            raise ValidationError(
                {"revenue_earned": "Earned revenue requires a signed commission and a closed deal."}
            )
        if self.payments_received > self.invoices_issued:
            raise ValidationError(
                {"payments_received": "Payments received cannot exceed invoices issued."}
            )

    @property
    def outstanding_receivable(self):
        return max(self.invoices_issued - self.payments_received, Decimal("0"))


def validate_image_size(image):
    if image.size > 8 * 1024 * 1024:
        raise ValidationError("Each image must be 8 MB or smaller.")


def validate_image_extension(image):
    FileExtensionValidator(["jpg", "jpeg", "png", "webp"])(image)


def _decimal(value):
    return Decimal(str(value or 0))


def _date(value):
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
