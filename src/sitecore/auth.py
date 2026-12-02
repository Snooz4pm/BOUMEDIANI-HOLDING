from functools import wraps
from urllib.parse import urlencode

from django.http import HttpResponseForbidden
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme

from .store import (
    AnonymousStaff,
    AppwriteServiceError,
    get_store,
    logout_from_appwrite,
)


SESSION_KEY = "appwrite_session_record"


class AppwriteAuthMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.user = AnonymousStaff()
        record_id = request.session.get(SESSION_KEY)
        if record_id:
            store = get_store()
            session_record = store.get(record_id)
            if not session_record or not session_record.get("secret"):
                request.session.flush()
            else:
                try:
                    request.user = store.authenticate(session_record["secret"])
                except AppwriteServiceError as error:
                    if error.status_code in {401, 403, 404}:
                        store.delete(record_id)
                        request.session.flush()
                    else:
                        raise
        return self.get_response(request)


def staff_required(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            next_url = request.get_full_path()
            query = urlencode({"next": next_url})
            return redirect(f"{reverse('admin-login')}?{query}")
        if not request.user.is_staff:
            return HttpResponseForbidden("Staff access is required.")
        return view(request, *args, **kwargs)

    return wrapped


def safe_login_redirect(request, candidate):
    if candidate and url_has_allowed_host_and_scheme(
        candidate, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return candidate
    return reverse("staff-dashboard")


def revoke_login_session(request):
    record_id = request.session.get(SESSION_KEY)
    if not record_id:
        request.session.flush()
        return
    store = get_store()
    record = store.get(record_id)
    if record and record.get("secret"):
        logout_from_appwrite(record["secret"])
    store.delete(record_id)
    request.session.flush()
