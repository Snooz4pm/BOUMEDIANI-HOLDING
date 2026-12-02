import hashlib
from datetime import datetime, timedelta
from ipaddress import ip_address

from django.conf import settings
from django.utils import timezone

from .store import AppwriteServiceError, get_store

RATE_LIMIT_WINDOW = timedelta(minutes=10)


def _client_ip(request):
    remote_ip = request.META.get("REMOTE_ADDR", "")
    try:
        current_ip = ip_address(remote_ip)
    except ValueError:
        return "unknown"
    if not any(current_ip in network for network in settings.TRUSTED_PROXIES):
        return str(current_ip)
    forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if not forwarded_for:
        return str(current_ip)
    for forwarded_ip in reversed(forwarded_for.split(",")):
        if not any(current_ip in network for network in settings.TRUSTED_PROXIES):
            break
        try:
            current_ip = ip_address(forwarded_ip.strip())
        except ValueError:
            return str(ip_address(remote_ip))
    return str(current_ip)


def submission_allowed(request, endpoint, maximum=5):
    now = timezone.now()
    remote_ip = _client_ip(request)
    key = hashlib.sha256(f"{endpoint}:{remote_ip}".encode("utf-8")).hexdigest()[:32]
    store = get_store()
    record = store.get(key)
    if not record:
        values = {
            "endpoint": endpoint,
            "window_started_at": now.isoformat(),
            "count": 1,
        }
        try:
            store.create("rate_limit", values, record_id=key)
            return True
        except AppwriteServiceError as error:
            if error.status_code != 409:
                raise
            record = store.get(key)
            if not record:
                raise

    try:
        window_started_at = datetime.fromisoformat(
            record["window_started_at"].replace("Z", "+00:00")
        )
    except (KeyError, AttributeError, ValueError) as error:
        raise AppwriteServiceError("Appwrite returned an invalid rate-limit record.") from error

    if now - window_started_at >= RATE_LIMIT_WINDOW:
        store.update(
            key,
            "rate_limit",
            {
                "endpoint": endpoint,
                "window_started_at": now.isoformat(),
                "count": 1,
            },
        )
        return True
    if int(record.get("count", 0)) >= maximum:
        return False
    store.update(
        key,
        "rate_limit",
        {
            "endpoint": endpoint,
            "window_started_at": window_started_at.isoformat(),
            "count": int(record.get("count", 0)) + 1,
        },
    )
    return True
