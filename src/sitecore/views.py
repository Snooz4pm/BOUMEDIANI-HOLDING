import json
import logging
import mimetypes
import secrets
from decimal import Decimal, InvalidOperation
from smtplib import SMTPException
from socket import error as SocketError
from xml.sax.saxutils import escape

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.http import Http404, HttpResponse, HttpResponseNotAllowed
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.http import require_GET, require_POST

from .auth import SESSION_KEY, revoke_login_session, safe_login_redirect, staff_required
from .forms import (
    BuyerEnquiryForm,
    GeneralEnquiryForm,
    PartnershipEnquiryForm,
    PropertySubmissionForm,
    StaffLoginForm,
)
from .locale_text import translate
from .models import (
    PROPERTY_TYPES,
    Article,
    FinancialRecord,
    Lead,
    Partner,
    Property,
    PropertyImage,
    Task,
)
from .security import submission_allowed
from .store import AppwriteServiceError, get_store, login_with_appwrite, logout_from_appwrite

logger = logging.getLogger(__name__)
PUBLIC_AVAILABILITY_OPTIONS = [
    (Property.Availability.AVAILABLE, "Available"),
    (Property.Availability.UNDER_OFFER, "Under offer"),
]
RECORD_TYPES = {
    "properties": ("property", "Properties"),
    "leads": ("lead", "Leads"),
    "tasks": ("task", "Tasks"),
    "activities": ("activity", "Activities"),
    "partners": ("partner", "Partners"),
    "articles": ("article", "Articles"),
    "financial-records": ("financial_record", "Financial records"),
}


def _base_context(request, **values):
    return {"language": request.site_language, **values}


def _payload(record):
    return {key: value for key, value in record.items() if key not in {"id", "kind"}}


def _image_from_record(record):
    return PropertyImage(
        id=record["id"],
        property_id=record.get("property_id", ""),
        file_id=record.get("file_id", ""),
        file_name=record.get("file_name", ""),
        alt_text=record.get("alt_text", ""),
        sort_order=int(record.get("sort_order", 0)),
    )


def _property_from_record(record, images=None):
    return Property(id=record["id"], images=images, **_payload(record))


def _images_for_property(store, property_id):
    records = [
        _image_from_record(image)
        for image in store.list("property_image")
        if image.get("property_id") == property_id
    ]
    return sorted(records, key=lambda image: (image.sort_order, image.id))


def _property_records():
    store = get_store()
    images = store.list("property_image")
    images_by_property = {}
    for image in images:
        images_by_property.setdefault(image.get("property_id"), []).append(_image_from_record(image))
    records = [
        _property_from_record(
            record,
            sorted(images_by_property.get(record["id"], []), key=lambda image: (image.sort_order, image.id)),
        )
        for record in store.list("property")
    ]
    return sorted(records, key=lambda record: record.created_at.isoformat() if record.created_at else "", reverse=True)


def _public_properties():
    return [
        record
        for record in _property_records()
        if record.publication_status == Property.Publication.PUBLISHED
        and record.availability
        in {Property.Availability.AVAILABLE, Property.Availability.UNDER_OFFER}
    ]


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
            f"Thank you for contacting BOUMEDIANI HOLDINGS. Your reference is {lead.reference}.",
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


def _create_lead(request, form, category, *, property_id=None):
    now = timezone.now().isoformat()
    record = get_store().create(
        "lead",
        {
            "reference": f"BP-L{timezone.now():%y%m}-{secrets.token_hex(4).upper()}",
            "contact_name": form.cleaned_data["contact_name"],
            "email": form.cleaned_data["email"],
            "phone": form.cleaned_data.get("phone", ""),
            "country": form.cleaned_data.get("country", ""),
            "category": category,
            "details": form.lead_details(),
            "source": request.path,
            "status": Lead.Status.NEW,
            "property_id": property_id,
            "created_at": now,
            "updated_at": now,
        },
    )
    return Lead(id=record["id"], **_payload(record))


def _form_context(request, page, form, **values):
    return _base_context(request, page=page, form=form, **values)


def home(request):
    return render(
        request,
        "sitecore/home.html",
        _base_context(request, page="home"),
    )


def estate(request):
    all_properties = _public_properties()
    properties = list(all_properties)
    property_type = request.GET.get("property_type", "")
    location = request.GET.get("location", "").strip()
    availability = request.GET.get("availability", "")
    min_price = request.GET.get("min_price", "")
    max_price = request.GET.get("max_price", "")
    bedrooms = request.GET.get("bedrooms", "")
    if property_type in dict(PROPERTY_TYPES):
        properties = [item for item in properties if item.property_type == property_type]
    if location:
        properties = [item for item in properties if location.casefold() in item.location.casefold()]
    if availability in {value for value, _ in PUBLIC_AVAILABILITY_OPTIONS}:
        properties = [item for item in properties if item.availability == availability]
    try:
        if min_price:
            floor = Decimal(min_price)
            properties = [
                item for item in properties
                if item.price is not None and not item.price_on_request and item.price >= floor
            ]
        if max_price:
            ceiling = Decimal(max_price)
            properties = [
                item for item in properties
                if item.price is not None and not item.price_on_request and item.price <= ceiling
            ]
        if bedrooms:
            minimum_bedrooms = int(bedrooms)
            properties = [
                item for item in properties
                if item.bedrooms is not None and item.bedrooms >= minimum_bedrooms
            ]
        if (min_price and Decimal(min_price) < 0) or (max_price and Decimal(max_price) < 0):
            raise InvalidOperation
        if bedrooms and int(bedrooms) < 0:
            raise ValueError
    except (ArithmeticError, ValueError):
        messages.error(
            request, translate("Please enter valid property filters.", request.site_language)
        )
    context = _base_context(
        request,
        page="estate",
        properties=properties,
        inventory_available=bool(all_properties),
        buyer_form=BuyerEnquiryForm(auto_id="buyer_%s"),
        property_form=PropertySubmissionForm(auto_id="property_%s"),
        filters=request.GET,
        property_types=PROPERTY_TYPES,
        availability_options=PUBLIC_AVAILABILITY_OPTIONS,
        locations=sorted({item.location for item in _public_properties()}),
    )
    return render(request, "sitecore/estate.html", context)


def property_detail(request, slug):
    property_record = next((item for item in _public_properties() if item.slug == slug), None)
    if property_record is None:
        raise Http404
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
    articles = [
        Article(id=record["id"], **_payload(record))
        for record in get_store().list("article")
        if record.get("status") == Article.Status.PUBLISHED
        and record.get("language") == request.site_language
    ]
    articles.sort(
        key=lambda article: (article.published_at or article.created_at).isoformat()
        if article.published_at or article.created_at
        else "",
        reverse=True,
    )
    return render(
        request,
        "sitecore/insights.html",
        _base_context(request, page="insights", articles=articles),
    )


def article_detail(request, slug):
    article_record = next(
        (
            Article(id=record["id"], **_payload(record))
            for record in get_store().list("article")
            if record.get("status") == Article.Status.PUBLISHED
            and record.get("language") == request.site_language
            and record.get("slug") == slug
        ),
        None,
    )
    if article_record is None:
        raise Http404
    return render(
        request,
        "sitecore/article_detail.html",
        _base_context(request, page="insights", article=article_record),
    )


def contact(request):
    brief_categories = {
        "private-client": "private_client",
        "commercial-coordination": "commercial_coordination",
    }
    initial_category = brief_categories.get(request.GET.get("brief"))
    return render(
        request,
        "sitecore/contact.html",
        _base_context(
            request,
            page="contact",
            form=GeneralEnquiryForm(
                initial={"category": initial_category} if initial_category else None
            ),
        ),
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
    public_properties = _public_properties()
    return render(
        request,
        "sitecore/estate.html",
        _base_context(
            request,
            page="estate",
            properties=public_properties,
            inventory_available=bool(public_properties),
            buyer_form=form,
            property_form=PropertySubmissionForm(auto_id="property_%s"),
            filters=request.GET,
            property_types=PROPERTY_TYPES,
            availability_options=PUBLIC_AVAILABILITY_OPTIONS,
            locations=sorted({item.location for item in public_properties}),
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
    form = PropertySubmissionForm(request.POST, request.FILES, auto_id="property_%s")
    if not form.is_valid():
        public_properties = _public_properties()
        return render(
            request,
            "sitecore/estate.html",
            _base_context(
                request,
                page="estate",
                properties=public_properties,
                inventory_available=bool(public_properties),
                buyer_form=BuyerEnquiryForm(auto_id="buyer_%s"),
                property_form=form,
                filters=request.GET,
                property_types=PROPERTY_TYPES,
                availability_options=PUBLIC_AVAILABILITY_OPTIONS,
                locations=sorted({item.location for item in public_properties}),
            ),
            status=400,
        )

    data = form.cleaned_data
    now = timezone.now().isoformat()
    property_record = get_store().create(
        "property",
        {
            "reference": f"BP-{timezone.now():%y%m}-{secrets.token_hex(4).upper()}",
            "title": data["title"],
            "slug": f"{slugify(data['title'])[:180] or 'property'}-{secrets.token_hex(3)}",
            "description": data["description"],
            "property_type": data["property_type"],
            "location": data["location"],
            "price": str(data["price"]) if data["price"] is not None else None,
            "price_on_request": data["price_on_request"] or data["price"] is None,
            "land_area_sqm": data.get("land_area_sqm"),
            "built_area_sqm": data.get("built_area_sqm"),
            "bedrooms": data.get("bedrooms"),
            "bathrooms": data.get("bathrooms"),
            "availability": Property.Availability.AVAILABLE,
            "publication_status": Property.Publication.PENDING,
            "mandate_signed": False,
            "created_at": now,
            "updated_at": now,
        },
    )
    for index, image in enumerate(data["images"]):
        uploaded = get_store().upload(image)
        try:
            get_store().create(
                "property_image",
                {
                    "property_id": property_record["id"],
                    "file_id": uploaded.id,
                    "file_name": image.name,
                    "alt_text": property_record["title"],
                    "sort_order": index,
                },
            )
        except AppwriteServiceError:
            get_store().delete_file(uploaded.id)
            raise

    lead_form_data = {
        "contact_name": data["contact_name"],
        "email": data["email"],
        "phone": data["phone"],
        "country": data.get("country", ""),
    }
    seller_details = form.lead_details()
    lead_record = get_store().create(
        "lead",
        {
            "reference": f"BP-L{timezone.now():%y%m}-{secrets.token_hex(4).upper()}",
            **lead_form_data,
            "category": Lead.Category.SELLER,
            "details": seller_details,
            "source": request.path,
            "status": Lead.Status.NEW,
            "property_id": property_record["id"],
            "created_at": now,
            "updated_at": now,
        },
    )
    _flash_submission_result(request, Lead(id=lead_record["id"], **_payload(lead_record)))
    messages.info(
        request,
        translate("We review every property submission before publication.", request.site_language),
    )
    return redirect("estate")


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
        get_store().create(
            "partner",
            {
                "organisation": form.cleaned_data.get("organisation", "")
                or form.cleaned_data["contact_name"],
                "contact_name": form.cleaned_data["contact_name"],
                "email": form.cleaned_data["email"],
                "phone": form.cleaned_data.get("phone", ""),
                "partner_type": form.cleaned_data["partner_type"],
                "relationship_status": Partner.Status.PROSPECT,
                "notes": form.cleaned_data["message"],
                "created_at": timezone.now().isoformat(),
            },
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
    store = get_store()
    image_record = store.get(image_id)
    if not image_record or image_record.get("kind") != "property_image":
        raise Http404
    property_record = store.get(image_record.get("property_id", ""))
    if not property_record or property_record.get("kind") != "property":
        raise Http404
    is_public = (
        property_record.get("publication_status") == Property.Publication.PUBLISHED
        and property_record.get("availability")
        in {Property.Availability.AVAILABLE, Property.Availability.UNDER_OFFER}
    )
    if not is_public and not request.user.is_staff:
        raise Http404
    content_type, _ = mimetypes.guess_type(image_record.get("file_name", ""))
    if content_type not in {"image/jpeg", "image/png", "image/webp"}:
        raise Http404
    response = HttpResponse(store.download(image_record["file_id"]), content_type=content_type)
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "public, max-age=3600" if is_public else "private, no-store"
    return response


@staff_required
def staff_dashboard(request):
    leads = [Lead(id=item["id"], **_payload(item)) for item in get_store().list("lead")]
    properties = _property_records()
    financial_records = [
        FinancialRecord(id=item["id"], **_payload(item))
        for item in get_store().list("financial_record")
    ]
    tasks = [Task(id=item["id"], **_payload(item)) for item in get_store().list("task")]
    partners = get_store().list("partner")
    totals = {
        "revenue": sum((item.revenue_earned for item in financial_records), Decimal("0")),
        "invoices": sum((item.invoices_issued for item in financial_records), Decimal("0")),
        "payments": sum((item.payments_received for item in financial_records), Decimal("0")),
    }
    context = {
        "staff_user": request.user,
        "lead_total": len(leads),
        "new_enquiries": sum(item.status == Lead.Status.NEW for item in leads),
        "qualified_prospects": sum(item.status == Lead.Status.QUALIFIED for item in leads),
        "buyer_opportunities": sum(
            item.category == Lead.Category.BUYER
            and item.status not in {Lead.Status.WON, Lead.Status.LOST}
            for item in leads
        ),
        "seller_opportunities": sum(
            item.category == Lead.Category.SELLER
            and item.status not in {Lead.Status.WON, Lead.Status.LOST}
            for item in leads
        ),
        "active_mandates": sum(
            item.publication_status == Property.Publication.PUBLISHED and item.mandate_signed
            for item in properties
        ),
        "published_properties": sum(
            item.publication_status == Property.Publication.PUBLISHED for item in properties
        ),
        "completed_transactions": sum(item.status == Lead.Status.WON for item in leads),
        "revenue_earned": totals["revenue"],
        "invoices_issued": totals["invoices"],
        "payments_received": totals["payments"],
        "outstanding_receivables": max(totals["invoices"] - totals["payments"], Decimal("0")),
        "open_tasks": sum(
            item.status not in {Task.Status.DONE, Task.Status.CANCELLED} for item in tasks
        ),
        "pending_properties": sum(
            item.publication_status == Property.Publication.PENDING for item in properties
        ),
        "partner_count": len(partners),
    }
    return render(request, "admin/sitecore_dashboard.html", context)


def admin_login(request):
    if request.method == "POST":
        return admin_login_submit(request)
    if request.method != "GET":
        return HttpResponseNotAllowed(["GET", "POST"])
    if request.user.is_authenticated and request.user.is_staff:
        return redirect("staff-dashboard")
    return render(
        request,
        "admin/login.html",
        {"form": StaffLoginForm(), "next": request.GET.get("next", "")},
    )


@require_POST
def admin_login_submit(request):
    form = StaffLoginForm(request.POST)
    next_url = request.POST.get("next", "")
    if form.is_valid():
        session = login_with_appwrite(
            form.cleaned_data["email"], form.cleaned_data["password"]
        )
        if session is None:
            form.add_error(None, "The email or password is incorrect.")
        else:
            identity = get_store().authenticate(session.secret)
            if not identity.is_staff:
                logout_from_appwrite(session.secret)
                form.add_error(None, "This account does not have staff access.")
            else:
                session_record = get_store().create(
                    "auth_session",
                    {
                        "secret": session.secret,
                        "user_id": session.userid,
                        "expires_at": session.expire,
                    },
                )
                request.session.flush()
                request.session[SESSION_KEY] = session_record["id"]
                return redirect(safe_login_redirect(request, next_url))
    return render(
        request,
        "admin/login.html",
        {"form": form, "next": next_url},
        status=400,
    )


@require_POST
def admin_logout(request):
    revoke_login_session(request)
    messages.success(request, "You have been signed out.")
    return redirect("admin-login")


@staff_required
def admin_home(request):
    return render(
        request,
        "admin/records.html",
        {"staff_user": request.user, "record_types": RECORD_TYPES},
    )


@staff_required
def admin_records(request, kind):
    try:
        record_kind, label = RECORD_TYPES[kind]
    except KeyError as error:
        raise Http404 from error
    records = get_store().list(record_kind)
    for record in records:
        record["display_name"] = (
            record.get("title")
            or record.get("contact_name")
            or record.get("organisation")
            or record.get("reference")
            or record["id"]
        )
        record["summary"] = record.get("reference") or record.get("email") or record.get("status", "")
    return render(
        request,
        "admin/record_list.html",
        {
            "staff_user": request.user,
            "kind": kind,
            "label": label,
            "records": records,
        },
    )


@staff_required
def admin_record_edit(request, kind, record_id=None):
    try:
        record_kind, label = RECORD_TYPES[kind]
    except KeyError as error:
        raise Http404 from error
    store = get_store()
    existing = store.get(record_id) if record_id else None
    if record_id and (not existing or existing.get("kind") != record_kind):
        raise Http404
    initial = json.dumps(_payload(existing) if existing else {}, ensure_ascii=False, indent=2)
    error_message = ""
    if request.method == "POST":
        submitted = request.POST.get("payload", "")
        try:
            values = json.loads(submitted)
            if not isinstance(values, dict):
                raise ValueError("The record must be a JSON object.")
            if not existing:
                _prepare_admin_record(record_kind, values)
            _validate_admin_record(record_kind, values)
            if existing:
                store.update(record_id, record_kind, values)
            else:
                store.create(record_kind, values)
            messages.success(request, f"{label[:-1] if label.endswith('s') else label} saved.")
            return redirect("admin-records", kind=kind)
        except (json.JSONDecodeError, ValueError, ValidationError, InvalidOperation) as error:
            error_message = str(error)
            initial = submitted
    elif request.method != "GET":
        return HttpResponseNotAllowed(["GET", "POST"])
    return render(
        request,
        "admin/record_form.html",
        {
            "staff_user": request.user,
            "kind": kind,
            "label": label,
            "record_id": record_id,
            "payload": initial,
            "error_message": error_message,
        },
        status=400 if error_message else 200,
    )


def _prepare_admin_record(kind, values):
    now = timezone.now().isoformat()
    if kind == "property":
        values.setdefault("reference", f"BP-{timezone.now():%y%m}-{secrets.token_hex(4).upper()}")
        values.setdefault(
            "slug",
            f"{slugify(values.get('title', 'property'))[:180]}-{secrets.token_hex(3)}",
        )
        values.setdefault("availability", Property.Availability.AVAILABLE)
        values.setdefault("publication_status", Property.Publication.DRAFT)
        values.setdefault("price_on_request", True)
        values.setdefault("mandate_signed", False)
        values.setdefault("created_at", now)
        values["updated_at"] = now
    elif kind == "lead":
        values.setdefault("reference", f"BP-L{timezone.now():%y%m}-{secrets.token_hex(4).upper()}")
        values.setdefault("status", Lead.Status.NEW)
        values.setdefault("source", "admin")
        values.setdefault("created_at", now)
        values["updated_at"] = now
    elif kind == "article":
        values.setdefault(
            "slug",
            f"{slugify(values.get('title', 'article'))[:180]}-{secrets.token_hex(3)}",
        )
        values.setdefault("created_at", now)
        values.setdefault("published_at", now if values.get("status") == Article.Status.PUBLISHED else None)
    else:
        values.setdefault("created_at", now)
    if kind == "financial_record":
        values.setdefault("updated_at", now)


def _validate_admin_record(kind, values):
    if kind == "property":
        required = ("title", "description", "property_type", "location")
        if any(not str(values.get(field, "")).strip() for field in required):
            raise ValueError("Property title, description, type and location are required.")
        if values.get("property_type") not in dict(PROPERTY_TYPES):
            raise ValueError("Choose a valid property type.")
        if values.get("publication_status") not in {
            Property.Publication.DRAFT,
            Property.Publication.PENDING,
            Property.Publication.PUBLISHED,
            Property.Publication.ARCHIVED,
        }:
            raise ValueError("Choose a valid publication status.")
    elif kind == "lead":
        if not values.get("contact_name") or not values.get("email"):
            raise ValueError("Lead contact name and email are required.")
        if values.get("category") not in dict(Lead.Category.choices):
            raise ValueError("Choose a valid lead category.")
    elif kind == "article":
        required = ("title", "slug", "summary", "body")
        if any(not str(values.get(field, "")).strip() for field in required):
            raise ValueError("Article title, slug, summary and body are required.")
        if values.get("language", "en") not in {"en", "fr"}:
            raise ValueError("Article language must be en or fr.")
    elif kind == "financial_record":
        record = FinancialRecord(**values)
        record.clean()


@staff_required
@require_POST
def admin_record_delete(request, kind, record_id):
    try:
        record_kind, _ = RECORD_TYPES[kind]
    except KeyError as error:
        raise Http404 from error
    store = get_store()
    record = store.get(record_id)
    if not record or record.get("kind") != record_kind:
        raise Http404
    if record_kind == "property":
        for image in _images_for_property(store, record_id):
            store.delete_file(image.file_id)
            store.delete(image.id)
    store.delete(record_id)
    messages.success(request, "Record deleted.")
    return redirect("admin-records", kind=kind)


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
        reverse("property-detail", kwargs={"slug": item.slug}) for item in _public_properties()
    )
    paths.extend(
        reverse("article-detail", kwargs={"slug": item.slug})
        for item in get_store().list("article")
        if item.get("status") == Article.Status.PUBLISHED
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
