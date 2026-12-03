import logging

from django.conf import settings
from django.http import HttpResponse
from django.utils.html import format_html, format_html_join
from django.utils.deprecation import MiddlewareMixin
from django.utils import translation

from .security import submission_allowed
from .store import AppwriteServiceError


GENERIC_APPWRITE_MESSAGE = "The Appwrite service is temporarily unavailable. Please try again later."
logger = logging.getLogger(__name__)


def _appwrite_error_details(exception):
    details = [
        ("Error", f"{type(exception).__name__}: {str(exception)}"),
        ("Status code", str(getattr(exception, "status_code", ""))),
    ]
    cause = exception.__cause__
    if cause is not None:
        details.append(("Cause type", type(cause).__name__))
        details.append(("Cause message", str(getattr(cause, "message", None) or cause)))
        for attribute in ("code", "type"):
            value = getattr(cause, attribute, None)
            if value:
                details.append((f"Cause {attribute}", str(value)))
    rows = format_html_join(
        "", "<tr><th>{}</th><td><code>{}</code></td></tr>", details
    )
    return format_html(
        "<!doctype html><html><head><title>Appwrite error</title>"
        "<style>body{{font-family:system-ui,sans-serif;margin:2rem;line-height:1.5}}"
        "th{{text-align:left;padding-right:1rem;vertical-align:top}}"
        "td,th{{padding:.25rem 0}}code{{white-space:pre-wrap;word-break:break-word}}</style>"
        "</head><body><h1>Appwrite service error</h1><p>{}</p>"
        "<table>{}</table><p><small>Shown because DEBUG is enabled.</small></p>"
        "</body></html>",
        GENERIC_APPWRITE_MESSAGE,
        rows,
    )


class AppwriteAvailabilityMiddleware(MiddlewareMixin):
    def process_exception(self, request, exception):
        if isinstance(exception, AppwriteServiceError):
            logger.exception("Appwrite error")
            if settings.DEBUG:
                return HttpResponse(_appwrite_error_details(exception), status=503)
            return HttpResponse(GENERIC_APPWRITE_MESSAGE, status=503)
        return None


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
