import json
import secrets
from decimal import Decimal
from io import BytesIO
from ipaddress import ip_network
from types import SimpleNamespace
from unittest.mock import patch

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, SimpleTestCase, override_settings
from django.urls import reverse
from PIL import Image

from .auth import SESSION_KEY
from .models import FinancialRecord, Lead, Property
from .security import _client_ip
from .store import AppwriteServiceError, AppwriteStore, StaffIdentity, set_store_for_tests


class MemoryStore:
    def __init__(self):
        self.records = {}
        self.files = {}
        self.identities = {}

    def create(self, kind, values, *, record_id=None):
        record_id = record_id or secrets.token_hex(12)
        if record_id in self.records:
            raise AppwriteServiceError("Duplicate record.", 409)
        record = {"id": record_id, "kind": kind, **json.loads(json.dumps(values))}
        self.records[record_id] = record
        return dict(record)

    def get(self, record_id):
        record = self.records.get(record_id)
        return dict(record) if record else None

    def list(self, kind):
        return [dict(record) for record in self.records.values() if record["kind"] == kind]

    def update(self, record_id, kind, values):
        if record_id not in self.records:
            raise AppwriteServiceError("Record not found.", 404)
        record = {"id": record_id, "kind": kind, **json.loads(json.dumps(values))}
        self.records[record_id] = record
        return dict(record)

    def delete(self, record_id):
        self.records.pop(record_id, None)

    def upload(self, uploaded_file):
        file_id = secrets.token_hex(12)
        self.files[file_id] = uploaded_file.read()
        return SimpleNamespace(id=file_id)

    def download(self, file_id):
        return self.files[file_id]

    def delete_file(self, file_id):
        self.files.pop(file_id, None)

    def authenticate(self, secret):
        return self.identities[secret]


def small_png():
    buffer = BytesIO()
    Image.new("RGB", (4, 4), color="white").save(buffer, format="PNG")
    return SimpleUploadedFile("property.png", buffer.getvalue(), content_type="image/png")


class ClientIpTests(SimpleTestCase):
    @override_settings(TRUSTED_PROXIES=[])
    def test_untrusted_forwarded_header_is_ignored(self):
        request = SimpleNamespace(
            META={
                "REMOTE_ADDR": "203.0.113.8",
                "HTTP_X_FORWARDED_FOR": "198.51.100.40",
            }
        )

        self.assertEqual(_client_ip(request), "203.0.113.8")

    @override_settings(TRUSTED_PROXIES=[ip_network("10.0.0.0/8")])
    def test_trusted_proxy_chain_resolves_client_ip(self):
        request = SimpleNamespace(
            META={
                "REMOTE_ADDR": "10.0.0.3",
                "HTTP_X_FORWARDED_FOR": "198.51.100.40, 10.0.0.2",
            }
        )

        self.assertEqual(_client_ip(request), "198.51.100.40")


class AppwriteSiteTests(SimpleTestCase):
    def setUp(self):
        self.store = MemoryStore()
        set_store_for_tests(self.store)

    def tearDown(self):
        set_store_for_tests(None)

    def buyer_payload(self, **overrides):
        data = {
            "contact_name": "Amina Client",
            "email": "amina@example.com",
            "phone": "+212600000000",
            "country": "France",
            "preferred_location": "Marrakech",
            "property_type": "villa",
            "budget_range": "2m_5m",
            "intended_use": "primary_residence",
            "acquisition_timeline": "6_12_months",
            "message": "Looking for a family home.",
        }
        data.update(overrides)
        return data

    def add_property(self, **overrides):
        record = {
            "reference": "BP-2601-ABCDEF12",
            "title": "Published Villa",
            "slug": "published-villa",
            "description": "Reviewed listing",
            "property_type": "villa",
            "location": "Marrakech",
            "price": "1000000.00",
            "price_on_request": False,
            "availability": Property.Availability.AVAILABLE,
            "publication_status": Property.Publication.PUBLISHED,
            "bedrooms": 3,
            "created_at": "2026-01-01T12:00:00+00:00",
        }
        record.update(overrides)
        return self.store.create("property", record)

    def login_as_staff(self, client=None):
        client = client or self.client
        identity = StaffIdentity(
            id="staff-user",
            name="Staff Operator",
            email="staff@example.com",
            labels=("staff",),
        )
        self.store.identities["valid-session"] = identity
        session_record = self.store.create(
            "auth_session", {"secret": "valid-session", "user_id": identity.id}
        )
        session = client.session
        session[SESSION_KEY] = session_record["id"]
        session.save()
        client.cookies[settings.SESSION_COOKIE_NAME] = session.session_key
        return client

    def test_buyer_enquiry_is_persisted_and_acknowledged(self):
        response = self.client.post(reverse("buyer-enquiry"), self.buyer_payload(), follow=True)

        self.assertEqual(response.status_code, 200)
        lead = self.store.list("lead")[0]
        self.assertEqual(lead["category"], Lead.Category.BUYER)
        self.assertTrue(lead["reference"].startswith("BP-L"))
        self.assertEqual(lead["details"]["preferred_location"], "Marrakech")
        self.assertContains(response, lead["reference"])
        self.assertContains(response, "Email notifications are not configured")

    def test_estate_without_public_inventory_guides_buyers_to_off_market_brief(self):
        response = self.client.get(reverse("estate"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "The right property may not be listed publicly.")
        self.assertContains(response, 'href="#buyer-enquiry"')
        self.assertNotContains(response, "No properties match those filters.")

    def test_estate_with_nonmatching_filter_keeps_filter_empty_state(self):
        self.add_property()

        response = self.client.get(reverse("estate"), {"location": "Casablanca"})

        self.assertContains(response, "No properties match those filters.")
        self.assertNotContains(response, "The right property may not be listed publicly.")

    def test_invalid_buyer_email_is_not_saved(self):
        response = self.client.post(
            reverse("buyer-enquiry"), self.buyer_payload(email="not-an-email")
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.store.list("lead"), [])
        self.assertContains(response, "Enter a valid email address.", status_code=400)

    def test_owner_submission_uploads_private_image_to_appwrite_storage(self):
        payload = {
            "contact_name": "Owner Name",
            "email": "owner@example.com",
            "phone": "+212611111111",
            "country": "Morocco",
            "title": "Courtyard House",
            "location": "Marrakech",
            "property_type": "riad",
            "price": "2500000",
            "price_on_request": "",
            "land_area_sqm": "120",
            "built_area_sqm": "160",
            "bedrooms": "3",
            "bathrooms": "2",
            "ownership_authority": "owner",
            "description": "A property submitted for review.",
            "preferred_contact": "email",
        }
        response = self.client.post(
            reverse("property-submission"), {**payload, "images": [small_png()]}
        )

        self.assertRedirects(response, reverse("estate"))
        property_record = self.store.list("property")[0]
        self.assertEqual(property_record["publication_status"], Property.Publication.PENDING)
        self.assertEqual(property_record["built_area_sqm"], 160)
        image = self.store.list("property_image")[0]
        self.assertGreater(len(self.store.files[image["file_id"]]), 0)
        lead = self.store.list("lead")[0]
        self.assertEqual(lead["category"], Lead.Category.SELLER)
        self.assertEqual(lead["property_id"], property_record["id"])
        self.assertEqual(
            self.client.get(reverse("property-image", args=[image["id"]])).status_code,
            404,
        )

    def test_owner_price_is_discarded_when_price_on_request_is_selected(self):
        response = self.client.post(
            reverse("property-submission"),
            {
                "contact_name": "Owner Name",
                "email": "owner@example.com",
                "phone": "+212611111111",
                "title": "Private Villa",
                "location": "Marrakech",
                "property_type": "villa",
                "price": "2500000",
                "price_on_request": "on",
                "ownership_authority": "owner",
                "description": "A property submitted for review.",
                "preferred_contact": "email",
            },
        )

        self.assertEqual(response.status_code, 302)
        property_record = self.store.list("property")[0]
        self.assertIsNone(property_record["price"])
        self.assertTrue(property_record["price_on_request"])

    def test_published_property_image_is_served_from_appwrite_storage(self):
        property_record = self.add_property()
        image_bytes = b"published-image"
        image_file = self.store.upload(SimpleUploadedFile("cover.png", image_bytes))
        image_record = self.store.create(
            "property_image",
            {
                "property_id": property_record["id"],
                "file_id": image_file.id,
                "file_name": "cover.png",
                "alt_text": "Villa exterior",
                "sort_order": 0,
            },
        )

        response = self.client.get(reverse("property-image", args=[image_record["id"]]))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/png")
        self.assertEqual(response.content, image_bytes)
        self.assertEqual(response["Cache-Control"], "public, max-age=3600")

    def test_buyer_catalogue_only_shows_published_listings(self):
        self.add_property()
        self.add_property(
            title="Unreviewed House",
            slug="unreviewed-house",
            publication_status=Property.Publication.PENDING,
        )

        response = self.client.get(reverse("estate"))

        self.assertContains(response, "Published Villa")
        self.assertNotContains(response, "Unreviewed House")

    def test_property_filters_are_applied(self):
        self.add_property()
        self.add_property(
            title="Riad in Fes",
            slug="riad-in-fes",
            property_type="riad",
            location="Fes",
            bedrooms=2,
        )

        response = self.client.get(
            reverse("estate"),
            {"property_type": "villa", "location": "Marrakech", "bedrooms": "3"},
        )

        self.assertContains(response, "Published Villa")
        self.assertNotContains(response, "Riad in Fes")

    def test_language_switch_changes_navigation_copy(self):
        response = self.client.get(reverse("home"), {"lang": "fr"})

        self.assertContains(response, "Immobilier")
        self.assertContains(response, "Partenariats")
        self.assertContains(response, "Trois expertises. Une approche réfléchie.")
        self.assertContains(response, 'lang="fr"')

    def test_primary_navigation_keeps_insights_route_in_secondary_links(self):
        response = self.client.get(reverse("home"))
        html = response.content.decode()
        primary_navigation = html.split('id="desktopNav"', 1)[1].split("</nav>", 1)[0]

        self.assertContains(response, "Private property.")
        self.assertContains(response, "Commercial perspective.")
        self.assertContains(response, "Three disciplines. One considered approach.")
        self.assertEqual(html.count("<section"), 4)
        self.assertEqual(html.count("<img"), 1)
        self.assertContains(response, "marrakech-hero.webp")
        self.assertNotContains(response, "No published property opportunities yet.")
        self.assertNotContains(response, "No unconfirmed partner is presented as an official partner.")
        self.assertNotContains(response, "Independent professionals provide their own services")
        self.assertIn(reverse("estate"), primary_navigation)
        self.assertIn(reverse("partnerships"), primary_navigation)
        self.assertIn(reverse("services"), primary_navigation)
        self.assertIn(reverse("contact"), primary_navigation)
        self.assertNotIn(reverse("about"), primary_navigation)
        self.assertNotIn(reverse("insights"), primary_navigation)
        self.assertIn(reverse("about"), html)
        self.assertContains(response, reverse("insights"))
        menu_button = html.split('<button class="hamb"', 1)[1].split("</button>", 1)[0]
        self.assertIn(">Menu", menu_button)
        self.assertNotIn("aria-label", menu_button)
        self.assertContains(response, "BOUMEDIANI HOLDINGS")
        self.assertEqual(primary_navigation.count("<a "), 4)
        self.assertNotContains(response, "<svg")

    def test_homepage_disclaimers_are_on_terms_page(self):
        response = self.client.get(reverse("terms"))

        self.assertContains(response, "No unconfirmed partner is presented as an official partner.")
        self.assertContains(
            response,
            "Independent professionals provide their own services and remain responsible for any regulated advice or work.",
        )

    def test_service_pages_present_external_divisions_without_internal_tools(self):
        response = self.client.get(reverse("services"))
        home = self.client.get(reverse("home"))
        estate = self.client.get(reverse("estate"))
        partnerships = self.client.get(reverse("partnerships"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Private Client Services")
        self.assertContains(response, "Quiet execution for complex personal briefs.")
        self.assertContains(response, "One point of coordination from initial brief to handover.")
        self.assertContains(response, "Sourcing support, viewing coordination, due diligence logistics")
        self.assertContains(response, "Practical local setup")
        self.assertContains(response, "handled discreetly on request")
        self.assertContains(response, "Identifying, vetting, and coordinating independent local specialists")
        self.assertContains(response, "All coordination is subject to agreed scope, availability, and confirmation.")
        self.assertContains(response, reverse("contact") + "?brief=private-client")
        self.assertContains(response, reverse("contact") + "?brief=commercial-coordination")
        self.assertContains(
            response,
            "Independent professionals and institutions remain responsible for their own regulated advice and services. BOUMEDIANI HOLDINGS does not provide investment advice or hold client funds.",
        )
        self.assertContains(response, "Commercial & Investment Coordination")
        self.assertContains(estate, "Property, considered.")
        self.assertContains(partnerships, "Cross-Border Mandate & Referral Governance")
        self.assertContains(partnerships, "written commercial terms")
        self.assertContains(partnerships, "Our network also includes concierge")
        self.assertContains(partnerships, "NDA-backed")
        self.assertContains(partnerships, "Direct partner review within 48 business hours.")
        self.assertContains(partnerships, "What to include in your brief")
        self.assertContains(partnerships, "Phone (optional)")
        self.assertContains(partnerships, "Organisation (optional)")
        self.assertContains(home, "Three disciplines. One considered approach.")
        self.assertNotContains(response, "BOUMEDIANI SIGNAL")
        self.assertNotContains(response, "SYNTRA")
        self.assertContains(response, "Independent professionals and institutions")

    def test_partnership_page_translates_governance_and_form_copy_into_french(self):
        response = self.client.get(reverse("partnerships"), {"lang": "fr"})

        self.assertContains(response, "Gouvernance des mandats et recommandations transfrontalières")
        self.assertContains(response, "Normes de collaboration")
        self.assertContains(response, "sous 48 heures ouvrées")
        self.assertContains(response, "Éléments à inclure dans votre brief")
        self.assertContains(response, "Type de partenaire")
        self.assertContains(response, "Agence immobilière")
        self.assertContains(response, "Promoteur immobilier")
        self.assertContains(response, "Société de conciergerie")
        self.assertContains(response, "Professionnel de l&#x27;immobilier")
        self.assertContains(response, "Prestataire de services aux entreprises")
        self.assertContains(response, "Partenaire de recommandation commerciale")
        self.assertContains(response, "Autre")
        self.assertContains(response, "Nom complet")
        self.assertContains(response, "E-mail")
        self.assertContains(response, "Téléphone (facultatif)")
        self.assertContains(response, "Organisation (facultatif)")
        self.assertContains(response, "Message")
        self.assertContains(response, "Envoyer la demande")
        self.assertNotContains(response, "Cross-Border Mandate & Referral Governance")
        self.assertNotContains(response, "Partner type")
        self.assertNotContains(response, "Real estate agency")
        self.assertNotContains(response, "Property developer")
        self.assertNotContains(response, "Concierge company")
        self.assertNotContains(response, "Property professional")
        self.assertNotContains(response, "Business service provider")
        self.assertNotContains(response, "Commercial referral partner")
        self.assertNotContains(response, "Direct partner review within 48 business hours.")

    def test_contact_preselects_category_from_service_brief(self):
        private_client = self.client.get(
            reverse("contact"), {"brief": "private-client"}
        )
        commercial = self.client.get(
            reverse("contact"), {"brief": "commercial-coordination"}
        )
        invalid = self.client.get(reverse("contact"), {"brief": "unrecognized"})

        self.assertContains(
            private_client, '<option value="private_client" selected>Private client services</option>'
        )
        self.assertContains(
            commercial,
            '<option value="commercial_coordination" selected>Commercial coordination</option>',
        )
        self.assertNotContains(invalid, 'value="unrecognized"')

    def test_public_pages_and_legal_starters_render(self):
        names = [
            "home",
            "estate",
            "services",
            "about",
            "partnerships",
            "insights",
            "contact",
            "privacy",
            "terms",
            "cookies",
            "robots",
            "sitemap",
        ]

        for name in names:
            with self.subTest(page=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)

    def test_partnership_enquiry_creates_lead_and_prospect(self):
        response = self.client.post(
            reverse("partnership-enquiry"),
            {
                "contact_name": "Partner Contact",
                "email": "partner@example.com",
                "phone": "+212600000000",
                "organisation": "Atlas Agency",
                "partner_type": "agency",
                "message": "Discuss listing referrals.",
            },
        )

        self.assertEqual(response.status_code, 302)
        lead = self.store.list("lead")[0]
        partner = self.store.list("partner")[0]
        self.assertEqual(lead["email"], partner["email"])
        self.assertEqual(partner["relationship_status"], "prospect")

    def test_articles_are_served_in_selected_language(self):
        article = self.store.create(
            "article",
            {
                "title": "Conseils immobiliers",
                "slug": "conseils-immobiliers",
                "summary": "Une perspective.",
                "body": "Informations éditoriales.",
                "language": "fr",
                "status": "published",
                "published_at": "2026-01-01T12:00:00+00:00",
            },
        )

        english = self.client.get(reverse("insights"))
        french = self.client.get(reverse("insights"), {"lang": "fr"})

        self.assertNotContains(english, article["title"])
        self.assertContains(french, article["title"])
        self.assertEqual(
            self.client.get(
                reverse("article-detail", args=[article["slug"]]), {"lang": "en"}
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                reverse("article-detail", args=[article["slug"]]), {"lang": "fr"}
            ).status_code,
            200,
        )

    def test_staff_dashboard_requires_appwrite_staff_label(self):
        response = self.client.get(reverse("staff-dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login/", response.url)

        self.login_as_staff()
        response = self.client.get(reverse("staff-dashboard"))

        self.assertEqual(response.status_code, 200)

    def test_public_enquiry_post_requires_csrf_token(self):
        client = Client(enforce_csrf_checks=True)

        response = client.post(reverse("buyer-enquiry"), self.buyer_payload())

        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.store.list("lead"), [])

    def test_admin_login_attempts_are_rate_limited(self):
        with patch("sitecore.views.login_with_appwrite", return_value=None):
            for _ in range(10):
                self.client.post(
                    reverse("admin-login"),
                    {"email": "unknown@example.com", "password": "invalid-password"},
                )

        response = self.client.post(
            reverse("admin-login"),
            {"email": "unknown@example.com", "password": "invalid-password"},
        )

        self.assertEqual(response.status_code, 429)

    def test_staff_login_uses_appwrite_and_keeps_secret_server_side(self):
        identity = StaffIdentity(
            id="staff-user",
            name="Staff Operator",
            email="staff@example.com",
            labels=("staff",),
        )
        self.store.identities["appwrite-session-secret"] = identity
        appwrite_session = SimpleNamespace(
            secret="appwrite-session-secret",
            userid="staff-user",
            expire="2027-01-01T00:00:00+00:00",
        )

        with patch("sitecore.views.login_with_appwrite", return_value=appwrite_session):
            response = self.client.post(
                reverse("admin-login"),
                {"email": "staff@example.com", "password": "valid-password"},
            )

        self.assertEqual(response.status_code, 302)
        cookie = response.cookies[settings.SESSION_COOKIE_NAME].value
        self.assertNotIn("appwrite-session-secret", cookie)
        self.assertEqual(self.client.get(reverse("staff-dashboard")).status_code, 200)

    def test_non_staff_appwrite_user_cannot_sign_in(self):
        self.store.identities["member-session"] = StaffIdentity(
            id="member-user",
            name="Member",
            email="member@example.com",
            labels=(),
        )
        appwrite_session = SimpleNamespace(
            secret="member-session",
            userid="member-user",
            expire="2027-01-01T00:00:00+00:00",
        )

        with (
            patch("sitecore.views.login_with_appwrite", return_value=appwrite_session),
            patch("sitecore.views.logout_from_appwrite") as revoke,
        ):
            response = self.client.post(
                reverse("admin-login"),
                {"email": "member@example.com", "password": "valid-password"},
            )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.store.list("auth_session"), [])
        revoke.assert_called_once_with("member-session")

    def test_staff_dashboard_uses_appwrite_records(self):
        self.login_as_staff()
        self.store.create(
            "lead",
            {
                "contact_name": "Qualified buyer",
                "email": "buyer@example.com",
                "category": Lead.Category.BUYER,
                "status": Lead.Status.QUALIFIED,
            },
        )
        self.add_property(mandate_signed=True)

        response = self.client.get(reverse("staff-dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["lead_total"], 1)
        self.assertEqual(response.context["qualified_prospects"], 1)
        self.assertEqual(response.context["active_mandates"], 1)
        self.assertContains(response, "MAD 0.00")

    def test_staff_can_create_edit_and_archive_a_property(self):
        self.login_as_staff()
        values = {
            "title": "Admin Villa",
            "description": "Reviewed property details.",
            "property_type": "villa",
            "location": "Marrakech",
            "publication_status": "published",
            "mandate_signed": True,
        }
        created = self.client.post(
            reverse("admin-record-new", args=["properties"]),
            {"payload": json.dumps(values)},
        )

        self.assertRedirects(created, reverse("admin-records", args=["properties"]))
        property_record = self.store.list("property")[0]
        self.assertContains(self.client.get(reverse("estate")), "Admin Villa")
        values.update(
            {
                "title": "Archived Villa",
                "slug": property_record["slug"],
                "publication_status": "archived",
                "reference": property_record["reference"],
                "created_at": property_record["created_at"],
                "updated_at": property_record["updated_at"],
            }
        )
        edited = self.client.post(
            reverse("admin-record-edit", args=["properties", property_record["id"]]),
            {"payload": json.dumps(values)},
        )

        self.assertEqual(edited.status_code, 302)
        self.assertNotContains(self.client.get(reverse("estate")), "Archived Villa")

    def test_rate_limit_blocks_sixth_enquiry_in_window(self):
        for _ in range(5):
            self.assertEqual(
                self.client.post(reverse("buyer-enquiry"), self.buyer_payload()).status_code,
                302,
            )

        response = self.client.post(reverse("buyer-enquiry"), self.buyer_payload())

        self.assertEqual(response.status_code, 429)
        self.assertEqual(len(self.store.list("lead")), 5)

    def test_spam_trap_rejects_submission(self):
        response = self.client.post(
            reverse("buyer-enquiry"), self.buyer_payload(website="spam.example")
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.store.list("lead"), [])

    @override_settings(
        APPWRITE_ENDPOINT="",
        APPWRITE_PROJECT_ID="",
        APPWRITE_API_KEY="",
    )
    def test_missing_appwrite_configuration_returns_service_unavailable(self):
        set_store_for_tests(None)
        response = self.client.get(reverse("estate"))

        self.assertEqual(response.status_code, 503)
        self.assertContains(response, "Appwrite service", status_code=503)


class FinancialRecordTests(SimpleTestCase):
    def test_earned_revenue_requires_signed_and_closed_deal(self):
        record = FinancialRecord(
            title="Unsigned proposed commission",
            revenue_earned=Decimal("5000.00"),
            signed_commission=False,
            deal_closed=True,
        )

        with self.assertRaises(ValidationError):
            record.clean()

    def test_outstanding_receivable_is_invoices_less_payments(self):
        record = FinancialRecord(
            title="Closed commission",
            invoices_issued=Decimal("10000.00"),
            payments_received=Decimal("4000.00"),
        )

        self.assertEqual(record.outstanding_receivable, Decimal("6000.00"))


@override_settings(
    APPWRITE_ENDPOINT="https://fra.cloud.appwrite.io/v1",
    APPWRITE_PROJECT_ID="test-project",
    APPWRITE_API_KEY="test-api-key",
    APPWRITE_DATABASE_ID="boumediani",
    APPWRITE_TABLE_ID="records",
    APPWRITE_BUCKET_ID="property-images",
)
class AppwriteStoreTests(SimpleTestCase):
    @patch("sitecore.store.TablesDB")
    def test_create_serializes_record_payload_and_returns_appwrite_id(self, tables_db):
        tables = tables_db.return_value
        tables.create_row.return_value = SimpleNamespace(
            id="appwrite-row-id",
            data={"kind": "financial_record", "payload": '{"amount":"12.50"}'},
        )
        store = AppwriteStore()

        record = store.create("financial_record", {"amount": Decimal("12.50")})

        self.assertEqual(record, {"id": "appwrite-row-id", "kind": "financial_record", "amount": "12.50"})
        data = tables.create_row.call_args.args[3]
        self.assertEqual(data["kind"], "financial_record")
        self.assertEqual(json.loads(data["payload"]), {"amount": "12.50"})
