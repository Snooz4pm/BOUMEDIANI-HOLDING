import json

from django import forms
from django.core.serializers.json import DjangoJSONEncoder

from .models import PROPERTY_TYPES, validate_image_extension, validate_image_size


INPUT_CLASS = "form-control"


class MultiImageInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultiImageField(forms.ImageField):
    widget = MultiImageInput

    def clean(self, data, initial=None):
        if not data:
            return []
        files = data if isinstance(data, (list, tuple)) else [data]
        if len(files) > 5:
            raise forms.ValidationError("You may attach up to five images.")
        return [
            super(MultiImageField, self).clean(image, initial)
            for image in files
        ]


class StyledForm(forms.Form):
    website = forms.CharField(required=False, widget=forms.HiddenInput, label="Leave blank")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if isinstance(field.widget, forms.HiddenInput):
                continue
            field.widget.attrs["class"] = INPUT_CLASS
            if field.required:
                field.widget.attrs["required"] = True

    def clean_website(self):
        value = self.cleaned_data["website"]
        if value:
            raise forms.ValidationError("Invalid submission.")
        return value

    def lead_details(self):
        details = {
            key: value
            for key, value in self.cleaned_data.items()
            if key not in {"website", "contact_name", "email", "phone", "country", "images"}
            and value not in (None, "")
        }
        return json.loads(json.dumps(details, cls=DjangoJSONEncoder))


class BuyerEnquiryForm(StyledForm):
    preferred_location = forms.ChoiceField(
        choices=[
            ("", "Select a location"),
            ("Marrakech", "Marrakech"),
            ("Casablanca", "Casablanca"),
            ("Rabat", "Rabat"),
            ("Tangier", "Tangier"),
            ("Agadir", "Agadir"),
            ("Other", "Other"),
        ],
        required=False,
    )
    preferred_location_other = forms.CharField(
        max_length=140, required=False, label="Other preferred location"
    )
    property_type = forms.ChoiceField(
        choices=[("", "Select a property type"), *PROPERTY_TYPES], required=False
    )
    bedrooms = forms.ChoiceField(
        choices=[
            ("", "Any number of bedrooms"),
            ("1", "1+"),
            ("2", "2+"),
            ("3", "3+"),
            ("4", "4+"),
            ("5", "5+"),
        ],
        required=False,
    )
    budget_range = forms.ChoiceField(
        choices=[
            ("", "Select a budget"),
            ("under_1m", "Under MAD 1,000,000"),
            ("1m_2m", "MAD 1,000,000–2,000,000"),
            ("2m_5m", "MAD 2,000,000–5,000,000"),
            ("5m_10m", "MAD 5,000,000–10,000,000"),
            ("over_10m", "Over MAD 10,000,000"),
            ("flexible", "Flexible"),
        ],
        required=False,
    )
    intended_use = forms.ChoiceField(
        choices=[
            ("", "Select an intended use"),
            ("primary_residence", "Primary residence"),
            ("second_home", "Second home"),
            ("investment", "Investment"),
            ("relocation", "Relocation"),
            ("other", "Other"),
        ],
        required=False,
    )
    acquisition_timeline = forms.ChoiceField(
        choices=[
            ("", "Select a timeline"),
            ("0_3_months", "Within 3 months"),
            ("3_6_months", "3–6 months"),
            ("6_12_months", "6–12 months"),
            ("12_plus_months", "12+ months"),
            ("flexible", "Flexible"),
        ],
        required=False,
    )
    message = forms.CharField(
        widget=forms.Textarea, label="Additional requirements", required=False
    )
    contact_name = forms.CharField(max_length=180, label="Full name")
    email = forms.EmailField()
    phone = forms.CharField(max_length=40, required=False, label="Phone / WhatsApp")
    country = forms.CharField(max_length=100, required=False, label="Country of residence")


class PropertySubmissionForm(StyledForm):
    title = forms.CharField(max_length=180, label="Property title")
    location = forms.CharField(max_length=140)
    property_type = forms.ChoiceField(choices=PROPERTY_TYPES)
    price = forms.DecimalField(
        max_digits=14, decimal_places=2, min_value=0, required=False, label="Asking price (MAD)"
    )
    price_on_request = forms.BooleanField(required=False, initial=True)
    land_area_sqm = forms.IntegerField(min_value=0, required=False, label="Land area (m²)")
    built_area_sqm = forms.IntegerField(min_value=0, required=False, label="Built area (m²)")
    bedrooms = forms.IntegerField(min_value=0, required=False)
    bathrooms = forms.IntegerField(min_value=0, required=False)
    ownership_authority = forms.ChoiceField(
        choices=[
            ("owner", "Property owner"),
            ("exclusive_mandate", "Exclusive marketing mandate"),
            ("authorized_representative", "Authorised representative"),
            ("developer", "Developer"),
        ],
        label="Marketing authority",
    )
    description = forms.CharField(widget=forms.Textarea)
    preferred_contact = forms.ChoiceField(
        choices=[("email", "Email"), ("phone", "Phone / WhatsApp")]
    )
    images = MultiImageField(
        required=False,
        validators=[validate_image_size, validate_image_extension],
        label="Supporting images (up to 5)",
    )
    contact_name = forms.CharField(max_length=180, label="Contact name")
    email = forms.EmailField()
    phone = forms.CharField(max_length=40, label="Phone / WhatsApp")
    country = forms.CharField(max_length=100, required=False)

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get("price_on_request"):
            cleaned_data["price"] = None
        return cleaned_data


class PartnershipEnquiryForm(StyledForm):
    contact_name = forms.CharField(max_length=180, label="Full name")
    email = forms.EmailField()
    phone = forms.CharField(max_length=40, required=False, label="Phone (optional)")
    organisation = forms.CharField(max_length=180, required=False, label="Organisation (optional)")
    partner_type = forms.ChoiceField(
        choices=[
            ("agency", "Real estate agency"),
            ("developer", "Property developer"),
            ("concierge", "Concierge company"),
            ("professional", "Property professional"),
            ("service_provider", "Business service provider"),
            ("referral", "Commercial referral partner"),
            ("other", "Other"),
        ]
    )
    message = forms.CharField(widget=forms.Textarea)


class GeneralEnquiryForm(StyledForm):
    contact_name = forms.CharField(max_length=180, label="Full name")
    email = forms.EmailField()
    phone = forms.CharField(max_length=40, required=False, label="Phone / WhatsApp")
    country = forms.CharField(max_length=100, required=False)
    category = forms.ChoiceField(
        choices=[
            ("general", "General enquiry"),
            ("buyer", "Buyer enquiry"),
            ("seller", "Seller enquiry"),
            ("partnership", "Partnership"),
            ("business", "Business services"),
            ("private_client", "Private client services"),
            ("commercial_coordination", "Commercial coordination"),
        ],
        label="Nature of enquiry",
    )
    message = forms.CharField(widget=forms.Textarea)


class StaffLoginForm(forms.Form):
    email = forms.EmailField(label="Email address")
    password = forms.CharField(
        label="Password",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = INPUT_CLASS
