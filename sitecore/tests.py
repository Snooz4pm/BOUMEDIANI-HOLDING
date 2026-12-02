from decimal import Decimal
from io import BytesIO
from ipaddress import ip_network
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from .models import Article, FinancialRecord, Lead, Partner, Property, PropertyImage
from .security import _client_ip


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


def small_png():
    buffer = BytesIO()
    Image.new("RGB", (4, 4), color="white").save(buffer, format="PNG")
    return SimpleUploadedFile("property.png", buffer.getvalue(), content_type="image/png")


class PublicSiteTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._media_directory = TemporaryDirectory()
        cls._media_settings = override_settings(MEDIA_ROOT=cls._media_directory.name)
        cls._media_settings.enable()

    @classmethod
    def tearDownClass(cls):
        cls._media_settings.disable()
        cls._media_directory.cleanup()
        super().tearDownClass()

    def buyer_payload(self, **overrides):
        data = {
            "contact_name": "Amina Client",
            "email": "amina@example.com",
            "phone": "+212600000000",
            "country": "France",
            "preferred_location": "Marrakech",
            "property_type": "villa",
            "budget_range": "MAD 2,000,000",
            "intended_use": "Primary residence",
            "acquisition_timeline": "Six months",
            "message": "Looking for a family home.",
        }
        data.update(overrides)
        return data

    def test_buyer_enquiry_is_persisted_and_acknowledged(self):
        response = self.client.post(
            reverse("buyer-enquiry"), self.buyer_payload(), follow=True
        )

        self.assertEqual(response.status_code, 200)
        lead = Lead.objects.get(email="amina@example.com")
        self.assertEqual(lead.category, Lead.Category.BUYER)
        self.assertTrue(lead.reference.startswith("BP-L"))
        self.assertEqual(lead.details["preferred_location"], "Marrakech")
        self.assertContains(response, lead.reference)
        self.assertContains(response, "Email notifications are not configured")

    def test_invalid_buyer_email_is_not_saved(self):
        response = self.client.post(
            reverse("buyer-enquiry"), self.buyer_payload(email="not-an-email")
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(Lead.objects.count(), 0)
        self.assertContains(
            response, "Enter a valid email address.", status_code=400
        )

    def test_owner_submission_is_private_until_reviewed(self):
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
            "ownership_authority": "Owner",
            "description": "A property submitted for review.",
            "preferred_contact": "email",
        }
        response = self.client.post(
            reverse("property-submission"),
            {**payload, "images": [small_png()]},
        )

        self.assertRedirects(response, reverse("estate"))
        property_record = Property.objects.get(title="Courtyard House")
        self.assertEqual(property_record.publication_status, Property.Publication.PENDING)
        self.assertEqual(property_record.built_area_sqm, 160)
        self.assertEqual(property_record.images.count(), 1)
        lead = Lead.objects.get(category=Lead.Category.SELLER)
        self.assertEqual(lead.property, property_record)
        self.assertFalse(
            self.client.get(reverse("estate")).context["properties"].filter(
                pk=property_record.pk
            ).exists()
        )
        image = PropertyImage.objects.get(property=property_record)
        self.assertEqual(
            self.client.get(reverse("property-image", args=[image.pk])).status_code, 404
        )

    def test_buyer_catalogue_only_shows_published_listings(self):
        Property.objects.create(
            title="Published Villa",
            description="Reviewed listing",
            property_type="villa",
            location="Marrakech",
            price=Decimal("1000000"),
            price_on_request=False,
            publication_status=Property.Publication.PUBLISHED,
        )
        Property.objects.create(
            title="Unreviewed House",
            description="Private submission",
            property_type="riad",
            location="Marrakech",
            publication_status=Property.Publication.PENDING,
        )

        response = self.client.get(reverse("estate"))

        self.assertContains(response, "Published Villa")
        self.assertNotContains(response, "Unreviewed House")

    def test_property_filters_are_applied(self):
        Property.objects.create(
            title="Villa in Marrakech",
            description="",
            property_type="villa",
            location="Marrakech",
            bedrooms=3,
            publication_status=Property.Publication.PUBLISHED,
        )
        Property.objects.create(
            title="Riad in Fes",
            description="",
            property_type="riad",
            location="Fes",
            bedrooms=2,
            publication_status=Property.Publication.PUBLISHED,
        )

        response = self.client.get(
            reverse("estate"),
            {"property_type": "villa", "location": "Marrakech", "bedrooms": "3"},
        )

        self.assertContains(response, "Villa in Marrakech")
        self.assertNotContains(response, "Riad in Fes")

    def test_language_switch_changes_navigation_copy(self):
        response = self.client.get(reverse("home"), {"lang": "fr"})

        self.assertContains(response, "Immobilier")
        self.assertContains(response, "Partenariats")
        self.assertContains(response, 'lang="fr"')
        self.assertContains(response, "Immobilier")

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
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)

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
        lead = Lead.objects.get(category=Lead.Category.PARTNERSHIP)
        partner = Partner.objects.get(organisation="Atlas Agency")
        self.assertEqual(lead.email, partner.email)
        self.assertEqual(partner.relationship_status, Partner.Status.PROSPECT)

    def test_articles_are_served_in_selected_language(self):
        article = Article.objects.create(
            title="Conseils immobiliers",
            slug="conseils-immobiliers",
            summary="Une perspective.",
            body="Informations éditoriales.",
            language="fr",
            status=Article.Status.PUBLISHED,
        )

        english = self.client.get(reverse("insights"))
        french = self.client.get(reverse("insights"), {"lang": "fr"})

        self.assertNotContains(english, article.title)
        self.assertContains(french, article.title)
        self.assertEqual(
            self.client.get(
                reverse("article-detail", args=[article.slug]), {"lang": "en"}
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                reverse("article-detail", args=[article.slug]), {"lang": "fr"}
            ).status_code,
            200,
        )

    def test_admin_dashboard_requires_staff_authentication(self):
        response = self.client.get(reverse("staff-dashboard"))

        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login/", response.url)

    def test_public_enquiry_post_requires_csrf_token(self):
        client = Client(enforce_csrf_checks=True)

        response = client.post(reverse("buyer-enquiry"), self.buyer_payload())

        self.assertEqual(response.status_code, 403)
        self.assertEqual(Lead.objects.count(), 0)

    def test_admin_login_attempts_are_rate_limited(self):
        for _ in range(10):
            self.client.post(
                "/admin/login/",
                {"username": "unknown", "password": "invalid-password"},
            )

        response = self.client.post(
            "/admin/login/",
            {"username": "unknown", "password": "invalid-password"},
        )

        self.assertEqual(response.status_code, 429)

    def test_staff_dashboard_uses_database_totals(self):
        user_model = get_user_model()
        user_model.objects.create_superuser(
            username="operator", email="operator@example.com", password="Test-password-43!"
        )
        Lead.objects.create(
            contact_name="Qualified buyer",
            email="buyer@example.com",
            category=Lead.Category.BUYER,
            status=Lead.Status.QUALIFIED,
        )
        Property.objects.create(
            title="Published mandate",
            description="Approved for listing",
            property_type="villa",
            location="Marrakech",
            publication_status=Property.Publication.PUBLISHED,
            mandate_signed=True,
        )

        self.client.login(username="operator", password="Test-password-43!")
        response = self.client.get(reverse("staff-dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["lead_total"], 1)
        self.assertEqual(response.context["qualified_prospects"], 1)
        self.assertEqual(response.context["active_mandates"], 1)
        self.assertContains(response, "MAD 0.00")

    def test_staff_can_create_edit_and_archive_a_property(self):
        user_model = get_user_model()
        operator = user_model.objects.create_superuser(
            username="property-operator",
            email="operator@example.com",
            password="Test-password-43!",
        )
        self.client.force_login(operator)
        add_url = reverse("admin:sitecore_property_add")
        property_fields = {
            "title": "Admin Villa",
            "slug": "admin-villa",
            "description": "Reviewed property details.",
            "property_type": "villa",
            "location": "Marrakech",
            "price": "",
            "price_on_request": "on",
            "land_area_sqm": "",
            "built_area_sqm": "",
            "bedrooms": "",
            "bathrooms": "",
            "mandate_signed": "on",
            "availability": "available",
            "publication_status": "published",
            "images-TOTAL_FORMS": "0",
            "images-INITIAL_FORMS": "0",
            "images-MIN_NUM_FORMS": "0",
            "images-MAX_NUM_FORMS": "1000",
            "_save": "Save",
        }

        created = self.client.post(add_url, property_fields)

        self.assertEqual(created.status_code, 302)
        property_record = Property.objects.get(title="Admin Villa")
        self.assertContains(self.client.get(reverse("estate")), "Admin Villa")

        property_fields.update(
            {
                "title": "Archived Villa",
                "slug": property_record.slug,
                "publication_status": "archived",
            }
        )
        edited = self.client.post(
            reverse("admin:sitecore_property_change", args=[property_record.pk]),
            property_fields,
        )

        self.assertEqual(edited.status_code, 302)
        property_record.refresh_from_db()
        self.assertEqual(property_record.title, "Archived Villa")
        self.assertEqual(property_record.publication_status, Property.Publication.ARCHIVED)
        estate_response = self.client.get(reverse("estate"))
        self.assertFalse(
            estate_response.context["properties"].filter(pk=property_record.pk).exists()
        )

    def test_rate_limit_blocks_sixth_enquiry_in_window(self):
        for _ in range(5):
            response = self.client.post(reverse("buyer-enquiry"), self.buyer_payload())
            self.assertEqual(response.status_code, 302)

        response = self.client.post(reverse("buyer-enquiry"), self.buyer_payload())

        self.assertEqual(response.status_code, 429)
        self.assertEqual(Lead.objects.count(), 5)

    def test_spam_trap_rejects_submission(self):
        response = self.client.post(
            reverse("buyer-enquiry"), self.buyer_payload(website="spam.example")
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(Lead.objects.count(), 0)


class FinancialRecordTests(TestCase):
    def test_earned_revenue_requires_signed_and_closed_deal(self):
        record = FinancialRecord(
            title="Unsigned proposed commission",
            revenue_earned=Decimal("5000.00"),
            signed_commission=False,
            deal_closed=True,
        )

        with self.assertRaises(ValidationError):
            record.save()

    def test_outstanding_receivable_is_invoices_less_payments(self):
        record = FinancialRecord(
            title="Closed commission",
            invoices_issued=Decimal("10000.00"),
            payments_received=Decimal("4000.00"),
        )

        self.assertEqual(record.outstanding_receivable, Decimal("6000.00"))
