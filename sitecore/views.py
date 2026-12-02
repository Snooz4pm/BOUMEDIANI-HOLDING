import logging
import mimetypes
from decimal import Decimal
from smtplib import SMTPException
from socket import error as SocketError
from xml.sax.saxutils import escape

from django.conf import settings
from django.contrib import admin
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Sum
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from .forms import (
    BuyerEnquiryForm,
    GeneralEnquiryForm,
    PartnershipEnquiryForm,
    PropertySubmissionForm,
)
from .models import (
    Article,
    FinancialRecord,
    Lead,
    Partner,
    Property,
    PropertyImage,
    Task,
)
from .locale_text import translate
from .security import submission_allowed

logger = logging.getLogger(__name__)
PUBLIC_AVAILABILITY_OPTIONS = [
    (Property.Availability.AVAILABLE, "Available"),
    (Property.Availability.UNDER_OFFER, "Under offer"),
]


def _base_context(request, **values):
    return {"language": request.site_language, **values}


def _public_properties():
    return Property.objects.filter(
        publication_status=Property.Publication.PUBLISHED,
        availability__in=[Property.Availability.AVAILABLE, Property.Availability.UNDER_OFFER],
    ).prefetch_related("images")


def _email_configuration_present():
    return bool(settings.EMAIL_HOST and settings.DEFAULT_FROM_EMAIL and settings.NOTIFICATION_EMAIL)


def _notify_enquiry(lead):
    if not _email_configuration_present():
        return False
    subject = f"Website enquiry {lead.reference}"
    body = (
        f"Reference: {lead.reference}\n"
        f"Name: {lead.contact_name}\n"
        f"Email: {lead.email}\n"
        f"Type: {lead.get_category_display()}\n\n"
        f"Details:\n{lead.details}"
    )
    try:
        send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [settings.NOTIFICATION_EMAIL])
        send_mail(
            f"We received your enquiry — {lead.reference}",
            f"Thank you for contacting BOUMEDIANI HOLDING. Your reference is {lead.reference}.",
            settings.DEFAULT_FROM_EMAIL,
            [lead.email],
        )
    except (SMTPException, SocketError, OSError):
        logger.exception("Email delivery failed for enquiry %s", lead.reference)
        return False
    return True


def _flash_submission_result(request, lead):
    messages.success(
        request,
        f"{translate('Your enquiry was saved as', request.site_language)} {lead.reference}.",
    )
    if not _email_configuration_present():
        messages.warning(
            request,
            translate(
                "Email notifications are not configured; your enquiry is safely stored for follow-up.",
                request.site_language,
            ),
        )
    elif not _notify_enquiry(lead):
        messages.warning(
            request,
            translate(
                "Email notification could not be sent; your enquiry is safely stored for follow-up.",
                request.site_language,
            ),
        )


def _create_lead(request, form, category):
    return Lead.objects.create(
        contact_name=form.cleaned_data["contact_name"],
        email=form.cleaned_data["email"],
        phone=form.cleaned_data.get("phone", ""),
        country=form.cleaned_data.get("country", ""),
        category=category,
        details=form.lead_details(),
        source=request.path,
    )


def _form_context(request, page, form, **values):
    return _base_context(request, page=page, form=form, **values)


def home(request):
    properties = _public_properties().filter(availability=Property.Availability.AVAILABLE)[:3]
    return render(
        request,
        "sitecore/home.html",
        _base_context(request, page="home", properties=properties),
    )


def estate(request):
    properties = _public_properties()
    property_type = request.GET.get("property_type", "")
    location = request.GET.get("location", "").strip()
    availability = request.GET.get("availability", "")
    min_price = request.GET.get("min_price", "")
    max_price = request.GET.get("max_price", "")
    bedrooms = request.GET.get("bedrooms", "")
    if property_type in dict(Property._meta.get_field("property_type").choices):
        properties = properties.filter(property_type=property_type)
    if location:
        properties = properties.filter(location__icontains=location)
    if availability in {value for value, _ in PUBLIC_AVAILABILITY_OPTIONS}:
        properties = properties.filter(availability=availability)
    try:
        if min_price:
            properties = properties.filter(price__gte=Decimal(min_price), price_on_request=False)
        if max_price:
            properties = properties.filter(price__lte=Decimal(max_price), price_on_request=False)
        if bedrooms:
            properties = properties.filter(bedrooms__gte=int(bedrooms))
    except (ArithmeticError, ValueError):
        messages.error(
            request, translate("Please enter valid property filters.", request.site_language)
        )
    context = _base_context(
        request,
        page="estate",
        properties=properties,
        buyer_form=BuyerEnquiryForm(auto_id="buyer_%s"),
        property_form=PropertySubmissionForm(auto_id="property_%s"),
        filters=request.GET,
        property_types=Property._meta.get_field("property_type").choices,
        availability_options=PUBLIC_AVAILABILITY_OPTIONS,
        locations=_public_properties().values_list("location", flat=True).distinct(),
    )
    return render(request, "sitecore/estate.html", context)


def property_detail(request, slug):
    property_record = get_object_or_404(
        _public_properties(), slug=slug
    )
    return render(
        request,
        "sitecore/property_detail.html",
        _base_context(request, page="estate", property=property_record),
    )


def services(request):
    return render(request, "sitecore/services.html", _base_context(request, page="services"))


def about(request):
    return render(request, "sitecore/about.html", _base_context(request, page="about"))


def partnerships(request):
    return render(
        request,
        "sitecore/partnerships.html",
        _base_context(request, page="partnerships", form=PartnershipEnquiryForm()),
    )


def insights(request):
    articles = Article.objects.filter(
        status=Article.Status.PUBLISHED, language=request.site_language
    )
    return render(
        request,
        "sitecore/insights.html",
        _base_context(request, page="insights", articles=articles),
    )


def article_detail(request, slug):
    article = get_object_or_404(
        Article.objects.filter(status=Article.Status.PUBLISHED, language=request.site_language),
        slug=slug,
    )
    return render(
        request,
        "sitecore/article_detail.html",
        _base_context(request, page="insights", article=article),
    )


def contact(request):
    return render(
        request,
        "sitecore/contact.html",
        _base_context(request, page="contact", form=GeneralEnquiryForm()),
    )


@require_POST
def buyer_enquiry(request):
    if not submission_allowed(request, "buyer"):
        return HttpResponse(
            translate("Please wait before submitting another enquiry.", request.site_language),
            status=429,
        )
    form = BuyerEnquiryForm(request.POST, auto_id="buyer_%s")
    if form.is_valid():
        lead = _create_lead(request, form, Lead.Category.BUYER)
        _flash_submission_result(request, lead)
        return redirect("estate")
    return render(
        request,
        "sitecore/estate.html",
        _base_context(
            request,
            page="estate",
            properties=_public_properties(),
            buyer_form=form,
            property_form=PropertySubmissionForm(auto_id="property_%s"),
            filters=request.GET,
            property_types=Property._meta.get_field("property_type").choices,
            availability_options=PUBLIC_AVAILABILITY_OPTIONS,
            locations=_public_properties().values_list("location", flat=True).distinct(),
        ),
        status=400,
    )


@require_POST
def property_submission(request):
    if not submission_allowed(request, "property"):
        return HttpResponse(
            translate("Please wait before submitting another enquiry.", request.site_language),
            status=429,
        )
    form = PropertySubmissionForm(
        request.POST, request.FILES, auto_id="property_%s"
    )
    if form.is_valid():
        data = form.cleaned_data
        with transaction.atomic():
            property_record = Property.objects.create(
                title=data["title"],
                description=data["description"],
                property_type=data["property_type"],
                location=data["location"],
                price=data["price"],
                price_on_request=data["price_on_request"] or data["price"] is None,
                land_area_sqm=data.get("land_area_sqm"),
                built_area_sqm=data.get("built_area_sqm"),
                bedrooms=data.get("bedrooms"),
                bathrooms=data.get("bathrooms"),
                publication_status=Property.Publication.PENDING,
            )
            for image in data["images"]:
                PropertyImage.objects.create(
                    property=property_record, image=image, alt_text=property_record.title
                )
            lead = Lead.objects.create(
                contact_name=data["contact_name"],
                email=data["email"],
                phone=data["phone"],
                country=data.get("country", ""),
                category=Lead.Category.SELLER,
                details=form.lead_details(),
                source=request.path,
                property=property_record,
            )
        _flash_submission_result(request, lead)
        messages.info(
            request,
            translate("We review every property submission before publication.", request.site_language),
        )
        return redirect("estate")
    return render(
        request,
        "sitecore/estate.html",
        _base_context(
            request,
            page="estate",
            properties=_public_properties(),
            buyer_form=BuyerEnquiryForm(auto_id="buyer_%s"),
            property_form=form,
            filters=request.GET,
            property_types=Property._meta.get_field("property_type").choices,
            availability_options=PUBLIC_AVAILABILITY_OPTIONS,
            locations=_public_properties().values_list("location", flat=True).distinct(),
        ),
        status=400,
    )


@require_POST
def partnership_enquiry(request):
    if not submission_allowed(request, "partnership"):
        return HttpResponse(
            translate("Please wait before submitting another enquiry.", request.site_language),
            status=429,
        )
    form = PartnershipEnquiryForm(request.POST)
    if form.is_valid():
        lead = _create_lead(request, form, Lead.Category.PARTNERSHIP)
        Partner.objects.create(
            organisation=form.cleaned_data.get("organisation", "")
            or form.cleaned_data["contact_name"],
            contact_name=form.cleaned_data["contact_name"],
            email=form.cleaned_data["email"],
            phone=form.cleaned_data.get("phone", ""),
            partner_type=form.cleaned_data["partner_type"],
            notes=form.cleaned_data["message"],
        )
        _flash_submission_result(request, lead)
        return redirect("partnerships")
    return render(
        request,
        "sitecore/partnerships.html",
        _form_context(request, "partnerships", form),
        status=400,
    )


@require_POST
def general_enquiry(request):
    if not submission_allowed(request, "general"):
        return HttpResponse(
            translate("Please wait before submitting another enquiry.", request.site_language),
            status=429,
        )
    form = GeneralEnquiryForm(request.POST)
    if form.is_valid():
        lead = _create_lead(request, form, form.cleaned_data["category"])
        _flash_submission_result(request, lead)
        return redirect("contact")
    return render(
        request,
        "sitecore/contact.html",
        _form_context(request, "contact", form),
        status=400,
    )


@require_GET
def property_image(request, image_id):
    image = get_object_or_404(PropertyImage.objects.select_related("property"), pk=image_id)
    is_public = (
        image.property.publication_status == Property.Publication.PUBLISHED
        and image.property.availability
        in {Property.Availability.AVAILABLE, Property.Availability.UNDER_OFFER}
    )
    if not is_public and not request.user.is_staff:
        raise Http404
    content_type, _ = mimetypes.guess_type(image.image.name)
    if content_type not in {"image/jpeg", "image/png", "image/webp"}:
        raise Http404
    response = FileResponse(image.image.open("rb"), content_type=content_type)
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "public, max-age=3600" if is_public else "private, no-store"
    return response


@staff_member_required
def staff_dashboard(request):
    records = FinancialRecord.objects.all()
    totals = records.aggregate(
        revenue=Sum("revenue_earned"),
        invoices=Sum("invoices_issued"),
        payments=Sum("payments_received"),
    )
    totals = {key: value or Decimal("0.00") for key, value in totals.items()}
    context = {
        **admin.site.each_context(request),
        "lead_total": Lead.objects.count(),
        "new_enquiries": Lead.objects.filter(status=Lead.Status.NEW).count(),
        "qualified_prospects": Lead.objects.filter(status=Lead.Status.QUALIFIED).count(),
        "buyer_opportunities": Lead.objects.filter(category=Lead.Category.BUYER).exclude(
            status__in=[Lead.Status.WON, Lead.Status.LOST]
        ).count(),
        "seller_opportunities": Lead.objects.filter(category=Lead.Category.SELLER).exclude(
            status__in=[Lead.Status.WON, Lead.Status.LOST]
        ).count(),
        "active_mandates": Property.objects.filter(
            publication_status=Property.Publication.PUBLISHED, mandate_signed=True
        ).count(),
        "published_properties": Property.objects.filter(
            publication_status=Property.Publication.PUBLISHED
        ).count(),
        "completed_transactions": Lead.objects.filter(status=Lead.Status.WON).count(),
        "revenue_earned": totals["revenue"],
        "invoices_issued": totals["invoices"],
        "payments_received": totals["payments"],
        "outstanding_receivables": max(totals["invoices"] - totals["payments"], Decimal("0")),
        "open_tasks": Task.objects.exclude(
            status__in=[Task.Status.DONE, Task.Status.CANCELLED]
        ).count(),
        "pending_properties": Property.objects.filter(
            publication_status=Property.Publication.PENDING
        ).count(),
        "partner_count": Partner.objects.count(),
    }
    return render(request, "admin/sitecore_dashboard.html", context)


@require_GET
def robots_txt(request):
    return HttpResponse(
        "User-agent: *\nAllow: /\nDisallow: /admin/\nDisallow: /staff/\nSitemap: "
        + request.build_absolute_uri(reverse("sitemap"))
        + "\n",
        content_type="text/plain",
    )


@require_GET
def sitemap(request):
    paths = [
        reverse("home"),
        reverse("estate"),
        reverse("services"),
        reverse("about"),
        reverse("partnerships"),
        reverse("insights"),
        reverse("contact"),
        reverse("privacy"),
        reverse("terms"),
        reverse("cookies"),
    ]
    paths.extend(
        reverse("property-detail", kwargs={"slug": slug})
        for slug in _public_properties().values_list("slug", flat=True)
    )
    paths.extend(
        reverse("article-detail", kwargs={"slug": slug})
        for slug in Article.objects.filter(status=Article.Status.PUBLISHED).values_list(
            "slug", flat=True
        )
    )
    locations = "".join(
        f"<url><loc>{escape(request.build_absolute_uri(path))}</loc></url>"
        for path in paths
    )
    return HttpResponse(
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        f"{locations}</urlset>",
        content_type="application/xml",
    )


def legal_page(request, kind):
    if kind not in {"privacy", "terms", "cookies"}:
        raise Http404
    return render(
        request,
        "sitecore/legal.html",
        _base_context(request, page="legal", legal_kind=kind),
    )
