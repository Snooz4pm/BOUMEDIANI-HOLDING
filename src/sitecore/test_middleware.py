from django.test import RequestFactory, SimpleTestCase, override_settings

from .middleware import (
    GENERIC_APPWRITE_MESSAGE,
    AppwriteAvailabilityMiddleware,
)
from .store import AppwriteServiceError


class AppwriteAvailabilityMiddlewareTests(SimpleTestCase):
    def setUp(self):
        self.middleware = AppwriteAvailabilityMiddleware(lambda request: None)
        self.request = RequestFactory().get("/")

    @override_settings(DEBUG=True)
    def test_logs_traceback_and_returns_exception_details(self):
        try:
            raise RuntimeError("Underlying transport failure")
        except RuntimeError as cause:
            try:
                raise AppwriteServiceError("Appwrite request failed.") from cause
            except AppwriteServiceError as error:
                with self.assertLogs("sitecore.middleware", level="ERROR") as logs:
                    response = self.middleware.process_exception(self.request, error)

        self.assertEqual(response.status_code, 503)
        self.assertIn(
            "AppwriteServiceError: Appwrite request failed.",
            response.content.decode(),
        )
        self.assertIn("Appwrite error", logs.output[0])
        self.assertIn("Traceback", logs.output[0])
        self.assertIn("Underlying transport failure", logs.output[0])

    @override_settings(DEBUG=False)
    def test_production_response_stays_generic_and_logs_error(self):
        try:
            raise AppwriteServiceError("Private diagnostic detail.")
        except AppwriteServiceError as error:
            with self.assertLogs("sitecore.middleware", level="ERROR") as logs:
                response = self.middleware.process_exception(self.request, error)

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.content.decode(), GENERIC_APPWRITE_MESSAGE)
        self.assertIn("Appwrite error", logs.output[0])
