# BOUMEDIANI HOLDING

Premium property and commercial group website for Marrakech. It keeps the
existing charcoal, ivory and restrained editorial layout. Django renders the
public pages; Appwrite Cloud provides authentication, application records and
private property-image storage.

## Run locally (Windows)

Requirements: Python 3.10 or later.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-local.txt
Copy-Item .env.example .env
```

In the Appwrite Cloud console:

1. Create a project, enable email/password authentication, and copy its project
   ID and region endpoint into `.env`.
2. Create a server API key with `databases.read`, `databases.write`,
   `tables.read`, `tables.write`, `columns.write`, `rows.read`, `rows.write`,
   `indexes.read`, `indexes.write`, `buckets.read`, `buckets.write`,
   `files.read`, and `files.write` scopes. Keep this key server-side; never put
   it in browser JavaScript or templates.
3. Set `APPWRITE_API_KEY` in `.env`, generate a long random
   `DJANGO_SECRET_KEY`, then provision the private database and image bucket:

```powershell
python manage.py provision_appwrite
python manage.py check
python manage.py runserver
```

`provision_appwrite` creates an Appwrite database, a private `records` table
with `kind` and `payload` columns, and a private image bucket. The IDs can be
changed with `APPWRITE_DATABASE_ID`, `APPWRITE_TABLE_ID`, and
`APPWRITE_BUCKET_ID`. Public forms and staff workflows return an explicit
service-unavailable response until valid Appwrite settings and resources exist.

To grant staff access, create the user in the Appwrite console and add the
`staff` label; use the `admin` label for an Appwrite project administrator.
There is no public registration or staff-role escalation flow. Only staff-
labelled users can sign in to `/admin/login/`.

## Deploy to Cloudflare Workers

This repository deploys Django to **Cloudflare Workers using Python Workers**.
It is not a Pages Functions project. The Worker source and Django packages live
under `src/`, and Wrangler serves collected static files from `staticfiles/`.

In the Cloudflare Workers build settings, replace `npx wrangler deploy` with:

```sh
python -m pip install uv && uv sync --group dev && uv run python scripts/deploy.py
```

The deploy script collects Django static files and then runs `pywrangler deploy`.
The Python Workers toolchain requires Python 3.13 or later and Node.js. The
Worker entry point is in `src/`, so Wrangler scans that source tree instead of
the repository root and does not bundle the root-level build virtual
environments. The `python_modules.exclude` setting applies only to vendored
modules under `python_modules/`. Wrangler configuration stores the non-secret
Appwrite endpoint and project ID. In the Worker's
**Settings → Variables and Secrets**, add these as secrets:

- `APPWRITE_API_KEY`
- `DJANGO_SECRET_KEY` (generate a separate long random value)

Preview variables contain only non-secret settings. Configure both credentials as
encrypted Cloudflare Worker secrets for previews as well; do not put their
values in `wrangler.jsonc`.
The Preview environment also defines a D1 binding named `PREVIEW`; application
records continue to use Appwrite.

Set `DJANGO_ALLOWED_HOSTS` to the exact `workers.dev` hostname Cloudflare assigns
and any custom domain you attach. If you use a custom domain, set
`DJANGO_CSRF_TRUSTED_ORIGINS` to its full HTTPS origin, for example
`https://www.example.com`. Do not add API keys or Django secrets to `wrangler.jsonc`.

## Features

- English/French public navigation, forms and page content.
- Property catalogue populated by approved listings, with filters, detail
  pages and protected Appwrite Storage image delivery.
- Buyer, seller, partnership and general enquiries stored in Appwrite with
  generated references; owner submissions remain pending review.
- Appwrite-authenticated private operations dashboard and CRM record editor.
- Appwrite TablesDB records for properties, leads, tasks, activities, partners,
  articles, financial records, rate limits and staff sessions.
- Earned-revenue validation requires a signed commission and a closed deal.
- CSRF protection, Appwrite-managed passwords and sessions, staff-label
  authorization, image validation, spam honeypot and submission rate limits.
- SEO metadata, `robots.txt`, XML sitemap and editable legal starter pages.

Staff CRM records are edited in the private JSON record editor. Each record
must be a JSON object; the editor validates essential property/article fields
and financial constraints before saving. Property images are uploaded through
the public owner-submission form and stored in the private Appwrite bucket.

## Routes

| Route | Purpose |
| --- | --- |
| `/` | Corporate homepage and published featured listings |
| `/estate/` | Property catalogue and buyer/owner forms |
| `/estate/<slug>/` | Published property detail |
| `/services/`, `/about/`, `/partnerships/`, `/insights/`, `/contact/` | Public service and editorial pages |
| `POST /enquiries/buyer/` | Save a buyer lead |
| `POST /enquiries/property/` | Save a seller lead and a property pending review |
| `POST /enquiries/partnership/` | Save a partnership lead and prospect |
| `POST /enquiries/general/` | Save a general enquiry |
| `/admin/login/` | Appwrite staff sign-in |
| `/staff/dashboard/` | Staff-only live operations and financial totals |
| `/admin/` | Private CRM record editor |

## Configuration and security

`.env.example` lists supported variables. In production, set `DJANGO_DEBUG=False`,
`DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, and the HTTPS/CSRF trusted origins.
The application uses signed, HttpOnly Django cookies to hold an opaque session
record ID; Appwrite session secrets stay in the private Appwrite database.
Secure-cookie and HSTS settings are enabled when debug mode is disabled.

The Appwrite API key is used only by the Django server for server-side database
and storage operations. Staff login uses Appwrite email/password sessions, and
the application checks the user's Appwrite labels on authenticated requests.
The `records` table has no public permissions. The image bucket is private and
files are delivered through a Django route that checks whether the listing is
published before serving an image.

If running behind a reverse proxy, set `DJANGO_TRUSTED_PROXIES` to its exact
CIDR ranges. Enable `DJANGO_TRUST_PROXY_SSL_HEADER=True` only when that trusted
proxy overwrites `X-Forwarded-Proto` and direct access to Waitress is blocked.

Optional SMTP delivery uses `EMAIL_HOST`, `DEFAULT_FROM_EMAIL`, and
`NOTIFICATION_EMAIL`. Enquiries still persist if SMTP is not configured, and
the visitor sees an explicit notice.

## Checks and deployment

```powershell
python manage.py check
python manage.py test sitecore.tests
python manage.py collectstatic --noinput
$env:PYTHONPATH = "src"
waitress-serve --listen=*:8000 boumediani.wsgi:application
```

The commands above are for local validation and serving. For Cloudflare, use
the Workers build command in the deployment section. Configure Appwrite Cloud
backups and retention, review the legal starter pages with a qualified Moroccan
professional, and restrict API key scopes to those required above. Existing
local SQLite files are no longer used by the application; business records and
uploads belong in Appwrite.

The original standalone HTML file is retained as a design reference.
