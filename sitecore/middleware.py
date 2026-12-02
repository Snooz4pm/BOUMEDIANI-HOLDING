from django.http import HttpResponse
from django.utils import translation

from .security import submission_allowed


class SiteLanguageMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        requested_language = request.GET.get("lang")
        if requested_language in {"en", "fr"}:
            request.session["site_language"] = requested_language
        request.site_language = request.session.get("site_language", "en")
        request.LANGUAGE_CODE = request.site_language
        with translation.override(request.site_language):
            response = self.get_response(request)
        response.setdefault("Content-Language", request.site_language)
        return response


class AdminLoginRateLimitMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if (
            request.path.rstrip("/") == "/admin/login"
            and request.method == "POST"
            and not submission_allowed(request, "admin-login", maximum=10)
        ):
            return HttpResponse("Too many login attempts. Please try again later.", status=429)
        return self.get_response(request)
