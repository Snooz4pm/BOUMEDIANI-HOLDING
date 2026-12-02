# BOUMEDIANI HOLDING

Premium property and commercial group website for Marrakech, with a persistent
property catalogue, enquiry CRM and private operations area. The public design
continues the existing charcoal, ivory and restrained editorial layout.

## Run locally (Windows)

Requirements: Python 3.10 or later.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Open `http://127.0.0.1:8000/`. The public site starts with no sample listings or
fabricated metrics. The database is stored in `db.sqlite3` by default.

The private administration and CRM are at `http://127.0.0.1:8000/admin/`.
The operations dashboard is at `http://127.0.0.1:8000/staff/dashboard/`.
There is no public administrator registration; provision an administrator with
`python manage.py createsuperuser`. Use Django groups and model permissions to
grant staff access appropriate to their role.

## Features

- English/French public navigation, forms and page content.
- Estate catalogue populated only by administrator-approved listings, with
  property filters, detail pages and protected image delivery.
- Buyer, seller, partnership and general enquiries stored in the database with
  generated references; owner submissions remain pending until reviewed.
- Private admin CRUD for properties, leads, tasks, activities, partners,
  articles and internal financial records.
- Financial validation prevents earned revenue from being recorded before a
  deal is closed and commission is signed.
- CSRF protection, Django password hashing/validation, staff-only admin access,
  file-size/image validation, a hidden spam field and a database-backed
  submission rate limit.
- SEO metadata, `robots.txt`, XML sitemap and editable legal starter pages.

## Routes and form operations

The public application is server-rendered HTML; it does not expose a public JSON
API. Its main routes are:

| Route | Purpose |
| --- | --- |
| `/` | Corporate homepage and published featured listings |
| `/estate/` | Property catalogue; filters accept type, location, availability, price and bedrooms |
| `/estate/<slug>/` | Published property detail |
| `/services/`, `/about/`, `/partnerships/`, `/insights/`, `/contact/` | Public service and editorial pages |
| `POST /enquiries/buyer/` | Save a buyer lead |
| `POST /enquiries/property/` | Save a seller lead and a property pending admin review |
| `POST /enquiries/partnership/` | Save a partnership lead and a prospect record |
| `POST /enquiries/general/` | Save a general enquiry |
| `/admin/` | Authenticated Django administration and CRM |
| `/staff/dashboard/` | Staff-only live operations and financial totals |

All public POST forms require CSRF tokens, validate server-side, apply a
per-endpoint submission limit, and save to the configured database. The admin
provides property publication/archive controls, lead pipeline/status/assignment
fields, activity and task records, partner and article management, and internal
financial tracking.

## Configuration

`.env.example` lists supported variables. Copy it to `.env` and set a long,
random `DJANGO_SECRET_KEY` before deployment. Local development defaults to
SQLite and generates a temporary development key if none is set.

Set `DJANGO_DEBUG=False` and configure `DJANGO_ALLOWED_HOSTS` and
`DJANGO_SECRET_KEY` in production. Set `DATABASE_URL` to a PostgreSQL connection
URL (including `sslmode=require` for Supabase); otherwise SQLite is used.
The project includes WhiteNoise for collected static files and Waitress as a
production WSGI server; for example, run
`waitress-serve --listen=*:8000 boumediani.wsgi:application` behind HTTPS.
Public forms allow up to five submissions per IP and endpoint per ten minutes;
admin login allows ten attempts per IP per ten minutes. If running behind a
reverse proxy, set `DJANGO_TRUSTED_PROXIES` to its exact CIDR ranges. Enable
`DJANGO_TRUST_PROXY_SSL_HEADER=True` only when that trusted proxy overwrites
`X-Forwarded-Proto` and direct access to Waitress is blocked.
`EMAIL_HOST`, `DEFAULT_FROM_EMAIL` and `NOTIFICATION_EMAIL` enable SMTP
notifications. Enquiries still persist if email is not configured, and the
visitor sees an explicit notice.

Uploaded images are stored under `media/` locally. Before production, configure
durable, access-controlled media storage and backups, terminate HTTPS at the
application or a trusted proxy, and review the legal starter pages with a
qualified Moroccan professional. Do not commit `.env`, the database, or
uploaded files.

## Database and checks

```powershell
python manage.py makemigrations
python manage.py migrate
python manage.py check
python manage.py test
python manage.py collectstatic --noinput
```

Schema migrations are committed in `sitecore/migrations/`. PostgreSQL can be
used without changing application models by setting `DATABASE_URL`.

## Email setup

When SMTP is configured, a new lead notification and a visitor receipt are sent.
Without SMTP settings the lead is still stored and the site reports that email
notifications are unavailable; it never claims an email was sent.

## Current scope

The public website, bilingual enquiry routes, property moderation, Django admin
CRM, task/activity/partner/article/finance records and database-backed dashboard
are implemented. Transactional mail requires provider credentials. Backups,
production media storage, legal review and production deployment configuration
remain operator tasks. SYNTRA is kept as proposed internal infrastructure, not
advertised as a current public software product.

The original standalone HTML file is retained as a design reference; the
Django application is the current runnable website.
