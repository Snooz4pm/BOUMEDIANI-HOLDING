import json
import logging
from dataclasses import dataclass
from decimal import Decimal
from datetime import date, datetime
from threading import RLock

from appwrite.client import Client
from appwrite.exception import AppwriteException
from appwrite.id import ID
from appwrite.input_file import InputFile
from appwrite.query import Query
from appwrite.services.account import Account
from appwrite.services.storage import Storage
from appwrite.services.tables_db import TablesDB
from requests import RequestException

from django.conf import settings

logger = logging.getLogger(__name__)
_store = None
_store_lock = RLock()


class AppwriteServiceError(Exception):
    def __init__(self, message, status_code=503):
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class StaffIdentity:
    id: str
    name: str
    email: str
    labels: tuple[str, ...]

    @property
    def is_authenticated(self):
        return True

    @property
    def is_active(self):
        return True

    @property
    def is_staff(self):
        return "staff" in self.labels or "admin" in self.labels

    @property
    def is_superuser(self):
        return "admin" in self.labels

    @property
    def is_anonymous(self):
        return False

    @property
    def username(self):
        return self.email

    @property
    def pk(self):
        return self.id

    def __str__(self):
        return self.name or self.email


class AnonymousStaff:
    is_authenticated = False
    is_active = False
    is_staff = False
    is_superuser = False
    is_anonymous = True
    username = ""
    pk = None

    def __str__(self):
        return "AnonymousUser"


def _client(*, user_session=None, include_key=True):
    if not settings.APPWRITE_ENDPOINT or not settings.APPWRITE_PROJECT_ID:
        raise AppwriteServiceError("Appwrite authentication is not configured.")
    if include_key and not settings.APPWRITE_API_KEY:
        raise AppwriteServiceError("The Appwrite server API key is not configured.")
    client = Client()
    client.set_endpoint(settings.APPWRITE_ENDPOINT)
    client.set_project(settings.APPWRITE_PROJECT_ID)
    if user_session:
        client.set_session(user_session)
    if include_key:
        client.set_key(settings.APPWRITE_API_KEY)
    return client


def _serialize(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    raise TypeError(f"Unsupported Appwrite JSON value: {type(value).__name__}")


def _from_row(row):
    raw = row.data
    payload = raw.get("payload", "{}") if isinstance(raw, dict) else "{}"
    try:
        values = json.loads(payload)
    except (TypeError, json.JSONDecodeError) as error:
        logger.exception("Appwrite returned an invalid record payload.")
        raise AppwriteServiceError("Appwrite returned an invalid record.") from error
    return {"id": row.id, "kind": raw.get("kind", ""), **values}


class AppwriteStore:
    def __init__(self):
        required = (
            settings.APPWRITE_ENDPOINT,
            settings.APPWRITE_PROJECT_ID,
            settings.APPWRITE_API_KEY,
            settings.APPWRITE_DATABASE_ID,
            settings.APPWRITE_TABLE_ID,
            settings.APPWRITE_BUCKET_ID,
        )
        if not all(required):
            raise AppwriteServiceError(
                "Configure APPWRITE_ENDPOINT, APPWRITE_PROJECT_ID, APPWRITE_API_KEY, "
                "APPWRITE_DATABASE_ID, APPWRITE_TABLE_ID and APPWRITE_BUCKET_ID."
            )
        client = _client()
        self.tables = TablesDB(client)
        self.storage = Storage(client)

    def _call(self, operation, function):
        try:
            return function()
        except AppwriteException as error:
            logger.warning("Appwrite %s request failed with status %s.", operation, error.code)
            raise AppwriteServiceError(
                f"Appwrite {operation} request failed.", error.code or 503
            ) from error
        except RequestException as error:
            logger.exception("Appwrite %s request could not reach the service.", operation)
            raise AppwriteServiceError(
                f"Appwrite {operation} service is unavailable."
            ) from error

    def create(self, kind, values, *, record_id=None):
        payload = json.dumps(values, ensure_ascii=False, default=_serialize)
        row = self._call(
            "record create",
            lambda: self.tables.create_row(
                settings.APPWRITE_DATABASE_ID,
                settings.APPWRITE_TABLE_ID,
                record_id or ID.unique(),
                {"kind": kind, "payload": payload},
                model_type=dict,
            ),
        )
        return _from_row(row)

    def get(self, record_id):
        try:
            row = self._call(
                "record read",
                lambda: self.tables.get_row(
                    settings.APPWRITE_DATABASE_ID,
                    settings.APPWRITE_TABLE_ID,
                    record_id,
                    model_type=dict,
                ),
            )
        except AppwriteServiceError as error:
            if error.status_code == 404:
                return None
            raise
        return _from_row(row)

    def list(self, kind):
        output = []
        offset = 0
        while True:
            result = self._call(
                "record list",
                lambda: self.tables.list_rows(
                    settings.APPWRITE_DATABASE_ID,
                    settings.APPWRITE_TABLE_ID,
                    queries=[
                        Query.equal("kind", [kind]),
                        Query.limit(100),
                        Query.offset(offset),
                    ],
                    model_type=dict,
                ),
            )
            output.extend(_from_row(row) for row in result.rows)
            if len(result.rows) < 100:
                return output
            offset += 100

    def update(self, record_id, kind, values):
        payload = json.dumps(values, ensure_ascii=False, default=_serialize)
        row = self._call(
            "record update",
            lambda: self.tables.update_row(
                settings.APPWRITE_DATABASE_ID,
                settings.APPWRITE_TABLE_ID,
                record_id,
                {"kind": kind, "payload": payload},
                model_type=dict,
            ),
        )
        return _from_row(row)

    def delete(self, record_id):
        return self._call(
            "record delete",
            lambda: self.tables.delete_row(
                settings.APPWRITE_DATABASE_ID,
                settings.APPWRITE_TABLE_ID,
                record_id,
            ),
        )

    def upload(self, uploaded_file):
        contents = uploaded_file.read()
        file_input = InputFile.from_bytes(
            contents,
            uploaded_file.name,
            getattr(uploaded_file, "content_type", None),
        )
        return self._call(
            "file upload",
            lambda: self.storage.create_file(
                settings.APPWRITE_BUCKET_ID,
                ID.unique(),
                file_input,
            ),
        )

    def download(self, file_id):
        return self._call(
            "file download",
            lambda: self.storage.get_file_download(settings.APPWRITE_BUCKET_ID, file_id),
        )

    def delete_file(self, file_id):
        return self._call(
            "file delete",
            lambda: self.storage.delete_file(settings.APPWRITE_BUCKET_ID, file_id),
        )

    def authenticate(self, session_secret):
        account = Account(_client(user_session=session_secret, include_key=False))
        user = self._call("session validation", account.get)
        return StaffIdentity(
            id=user.id,
            name=user.name,
            email=user.email,
            labels=tuple(user.labels or []),
        )


def get_store():
    global _store
    if _store is not None:
        return _store
    with _store_lock:
        if _store is None:
            _store = AppwriteStore()
    return _store


def set_store_for_tests(store):
    global _store
    _store = store


def login_with_appwrite(email, password):
    account = Account(_client(include_key=False))
    try:
        return account.create_email_password_session(email=email, password=password)
    except AppwriteException as error:
        if error.code in {400, 401, 409}:
            return None
        logger.warning("Appwrite sign-in failed with status %s.", error.code)
        raise AppwriteServiceError("Appwrite sign-in is unavailable.", error.code or 503) from error
    except RequestException as error:
        logger.exception("Appwrite sign-in could not reach the service.")
        raise AppwriteServiceError("Appwrite sign-in service is unavailable.") from error


def logout_from_appwrite(session_secret):
    account = Account(_client(user_session=session_secret, include_key=False))
    try:
        account.delete_session("current")
    except AppwriteException as error:
        if error.code not in {401, 404}:
            logger.warning("Appwrite sign-out failed with status %s.", error.code)
            raise AppwriteServiceError("Appwrite sign-out failed.", error.code or 503) from error
    except RequestException as error:
        logger.exception("Appwrite sign-out could not reach the service.")
        raise AppwriteServiceError("Appwrite sign-out service is unavailable.") from error
