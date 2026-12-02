import hashlib
from datetime import timedelta
from ipaddress import ip_address

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import SubmissionRateLimit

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
    key = hashlib.sha256(f"{endpoint}:{remote_ip}".encode("utf-8")).hexdigest()
    with transaction.atomic():
        SubmissionRateLimit.objects.filter(
            window_started_at__lt=now - (RATE_LIMIT_WINDOW * 2)
        ).delete()
        limit, _ = SubmissionRateLimit.objects.select_for_update().get_or_create(
            key=key, defaults={"window_started_at": now, "count": 0}
        )
        if now - limit.window_started_at >= RATE_LIMIT_WINDOW:
            limit.window_started_at = now
            limit.count = 1
            limit.save(update_fields=["window_started_at", "count"])
            return True
        if limit.count >= maximum:
            return False
        limit.count += 1
        limit.save(update_fields=["count"])
        return True
