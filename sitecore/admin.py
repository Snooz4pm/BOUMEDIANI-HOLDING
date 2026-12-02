from django.contrib import admin

from .models import (
    Activity,
    Article,
    FinancialRecord,
    Lead,
    Partner,
    Property,
    PropertyImage,
    Task,
)

admin.site.site_header = "BOUMEDIANI HOLDING administration"
admin.site.site_title = "BOUMEDIANI HOLDING"
admin.site.index_title = "Private operations and CRM"


class PropertyImageInline(admin.TabularInline):
    model = PropertyImage
    extra = 1


@admin.register(Property)
class PropertyAdmin(admin.ModelAdmin):
    list_display = (
        "reference",
        "title",
        "location",
        "property_type",
        "availability",
        "publication_status",
        "updated_at",
    )
    list_filter = ("publication_status", "availability", "property_type", "location")
    search_fields = ("reference", "title", "location", "description")
    readonly_fields = ("reference", "created_at", "updated_at")
    prepopulated_fields = {"slug": ("title",)}
    list_editable = ("publication_status", "availability")
    fieldsets = (
        ("Property", {"fields": ("reference", "title", "slug", "description", "property_type", "location")}),
        ("Details", {"fields": ("price", "price_on_request", "land_area_sqm", "built_area_sqm", "bedrooms", "bathrooms")}),
        ("Mandate and publication", {"fields": ("mandate_signed", "availability", "publication_status")}),
        ("Timestamps", {"fields": ("created_at", "updated_at")}),
    )
    inlines = [PropertyImageInline]


@admin.register(Lead)
class LeadAdmin(admin.ModelAdmin):
    list_display = (
        "reference",
        "contact_name",
        "email",
        "category",
        "status",
        "assigned_to",
        "created_at",
    )
    list_filter = ("category", "status", "created_at")
    search_fields = ("reference", "contact_name", "email", "phone")
    readonly_fields = ("reference", "created_at", "updated_at")
    list_editable = ("status", "assigned_to")
    fieldsets = (
        ("Contact", {"fields": ("reference", "contact_name", "email", "phone", "country")}),
        ("Enquiry", {"fields": ("category", "details", "source", "property")}),
        ("Pipeline", {"fields": ("status", "assigned_to", "created_at", "updated_at")}),
    )


@admin.register(Article)
class ArticleAdmin(admin.ModelAdmin):
    list_display = ("title", "language", "status", "published_at", "created_at")
    list_filter = ("language", "status")
    search_fields = ("title", "summary", "body")
    prepopulated_fields = {"slug": ("title",)}


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = ("title", "status", "due_at", "assigned_to", "lead", "property")
    list_filter = ("status", "due_at")
    search_fields = ("title", "description", "lead__reference", "property__reference")


@admin.register(Activity)
class ActivityAdmin(admin.ModelAdmin):
    list_display = ("lead", "activity_type", "created_by", "created_at")
    list_filter = ("activity_type", "created_at")
    search_fields = ("lead__reference", "lead__contact_name", "notes")
    readonly_fields = ("created_at",)


@admin.register(Partner)
class PartnerAdmin(admin.ModelAdmin):
    list_display = ("organisation", "partner_type", "relationship_status", "contact_name")
    list_filter = ("partner_type", "relationship_status")
    search_fields = ("organisation", "contact_name", "email")


@admin.register(FinancialRecord)
class FinancialRecordAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "signed_commission",
        "deal_closed",
        "revenue_earned",
        "invoices_issued",
        "payments_received",
        "outstanding_receivable",
    )
    list_filter = ("signed_commission", "deal_closed")
    search_fields = ("title", "lead__reference", "property__reference")
