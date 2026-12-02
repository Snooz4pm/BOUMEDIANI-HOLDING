from django.contrib import admin
from django.urls import path

from sitecore import views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("staff/dashboard/", views.staff_dashboard, name="staff-dashboard"),
    path("", views.home, name="home"),
    path("estate/", views.estate, name="estate"),
    path("estate/<slug:slug>/", views.property_detail, name="property-detail"),
    path("services/", views.services, name="services"),
    path("about/", views.about, name="about"),
    path("partnerships/", views.partnerships, name="partnerships"),
    path("insights/", views.insights, name="insights"),
    path("insights/<slug:slug>/", views.article_detail, name="article-detail"),
    path("contact/", views.contact, name="contact"),
    path("legal/privacy/", views.legal_page, {"kind": "privacy"}, name="privacy"),
    path("legal/terms/", views.legal_page, {"kind": "terms"}, name="terms"),
    path("legal/cookies/", views.legal_page, {"kind": "cookies"}, name="cookies"),
    path("enquiries/buyer/", views.buyer_enquiry, name="buyer-enquiry"),
    path("enquiries/property/", views.property_submission, name="property-submission"),
    path("enquiries/partnership/", views.partnership_enquiry, name="partnership-enquiry"),
    path("enquiries/general/", views.general_enquiry, name="general-enquiry"),
    path("property-images/<int:image_id>/", views.property_image, name="property-image"),
    path("robots.txt", views.robots_txt, name="robots"),
    path("sitemap.xml", views.sitemap, name="sitemap"),
]
