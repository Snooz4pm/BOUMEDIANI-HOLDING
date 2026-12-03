from appwrite.client import Client
from appwrite.enums.tables_db_index_type import TablesDBIndexType
from appwrite.exception import AppwriteException
from appwrite.services.storage import Storage
from appwrite.services.tables_db import TablesDB
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
import time


def _status_value(status):
    # The Appwrite SDK returns column statuses as enums but index statuses as strings.
    return getattr(status, "value", status)


class Command(BaseCommand):
    help = "Create the Appwrite database, records table and private image bucket."

    def handle(self, *args, **options):
        required = (
            settings.APPWRITE_ENDPOINT,
            settings.APPWRITE_PROJECT_ID,
            settings.APPWRITE_API_KEY,
        )
        if not all(required):
            raise CommandError(
                "Set APPWRITE_ENDPOINT, APPWRITE_PROJECT_ID and APPWRITE_API_KEY first."
            )

        client = (
            Client()
            .set_endpoint(settings.APPWRITE_ENDPOINT)
            .set_project(settings.APPWRITE_PROJECT_ID)
            .set_key(settings.APPWRITE_API_KEY)
        )
        tables = TablesDB(client)
        storage = Storage(client)

        self._ensure_resource(
            lambda: tables.get(settings.APPWRITE_DATABASE_ID),
            lambda: tables.create(
                database_id=settings.APPWRITE_DATABASE_ID,
                name="BOUMEDIANI HOLDING",
            ),
            "database",
        )
        table = self._ensure_resource(
            lambda: tables.get_table(
                settings.APPWRITE_DATABASE_ID, settings.APPWRITE_TABLE_ID
            ),
            lambda: tables.create_table(
                database_id=settings.APPWRITE_DATABASE_ID,
                table_id=settings.APPWRITE_TABLE_ID,
                name="Application records",
                row_security=False,
                columns=[
                    {"key": "kind", "type": "varchar", "size": 32, "required": True},
                    {"key": "payload", "type": "longtext", "required": True},
                ],
                description="Private server-managed application records.",
            ),
            "records table",
        )
        column_keys = {column.key for column in table.columns}
        if column_keys and not {"kind", "payload"}.issubset(column_keys):
            raise CommandError(
                "The configured Appwrite table is missing its required kind and payload columns."
            )
        self._ensure_resource(
            lambda: tables.get_index(
                settings.APPWRITE_DATABASE_ID,
                settings.APPWRITE_TABLE_ID,
                "kind_index",
            ),
            lambda: tables.create_index(
                database_id=settings.APPWRITE_DATABASE_ID,
                table_id=settings.APPWRITE_TABLE_ID,
                key="kind_index",
                type=TablesDBIndexType.KEY,
                columns=["kind"],
            ),
            "record-kind query index",
        )
        self._wait_for_table_ready(tables)
        self._ensure_resource(
            lambda: storage.get_bucket(settings.APPWRITE_BUCKET_ID),
            lambda: storage.create_bucket(
                bucket_id=settings.APPWRITE_BUCKET_ID,
                name="Property images",
                file_security=True,
                enabled=True,
                maximum_file_size=8 * 1024 * 1024,
                allowed_file_extensions=["jpg", "jpeg", "png", "webp"],
                antivirus=True,
                strip_metadata=True,
                description="Private property images served through the Django application.",
            ),
            "private property image bucket",
        )
        self.stdout.write(self.style.SUCCESS("Appwrite resources are ready."))

    def _ensure_resource(self, get_resource, create_resource, label):
        try:
            resource = get_resource()
            self.stdout.write(f"Found existing {label}.")
            return resource
        except AppwriteException as error:
            if error.code != 404:
                raise CommandError(
                    f"Could not inspect Appwrite {label} (HTTP {error.code})."
                ) from error
            try:
                resource = create_resource()
                self.stdout.write(f"Created {label}.")
                return resource
            except AppwriteException as create_error:
                if create_error.code != 409:
                    raise CommandError(
                        f"Could not create Appwrite {label} (HTTP {create_error.code})."
                    ) from create_error
                return get_resource()

    def _wait_for_table_ready(self, tables):
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            table = tables.get_table(
                settings.APPWRITE_DATABASE_ID, settings.APPWRITE_TABLE_ID
            )
            index = tables.get_index(
                settings.APPWRITE_DATABASE_ID,
                settings.APPWRITE_TABLE_ID,
                "kind_index",
            )
            column_keys = {column.key for column in table.columns}
            column_statuses = [_status_value(column.status) for column in table.columns]
            index_status = _status_value(index.status)
            columns_ready = {"kind", "payload"}.issubset(column_keys) and all(
                status == "available" for status in column_statuses
            )
            if columns_ready and index_status == "available":
                return
            if any(
                status in {"failed", "stuck"} for status in column_statuses
            ) or index_status in {"failed", "stuck"}:
                raise CommandError("Appwrite could not finish provisioning the records table.")
            time.sleep(1)
        raise CommandError("Timed out waiting for Appwrite table indexes and columns.")
