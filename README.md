# Wrights Hospital web application

## Phase 1 status

Phase 1 provides separate patient/staff sign-in and sign-out, staff TOTP MFA,
patient-owned account access, staff role checks, account provisioning, password
reset, rate limiting, idle session expiry, and security audit events. There is
no public sign-up. Staff roles are admin, reception, doctor, lab, pharmacy, and
finance.

The patient portal and staff workspaces are not linked from the public homepage
until the requested test deployment has been verified. Phase 2 (patient
registration and appointments) and Phase 3 (laboratory, pharmacy, billing, and
approved results) have not been implemented.

Use synthetic accounts and data only. Do not enter real patient information or
use this application for clinical care. A test deployment is not approval for
real patient data or a statement of regulatory compliance.
Synthetic mode labels the site "Test system" and only allows accounts with
`synthetic-` usernames, `.test` email addresses, and names marked "Synthetic".
Real patient data remains disabled unless the deployment is deliberately
reconfigured after the required review.

## Run locally with synthetic accounts

From PowerShell in the repository root:

```powershell
$env:DJANGO_DEBUG = "true"
$env:SQLITE_PATH = Join-Path $PWD "his-synthetic.sqlite3"
$env:SYNTHETIC_DATA_ONLY = "true"
$env:SITE_ENVIRONMENT_LABEL = "Test system"
$env:SYNTHETIC_TEST_PASSWORD = "Choose-A-Unique-Local-Only-Password"
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py seed_synthetic_users
python manage.py runserver
```

Open `http://127.0.0.1:8000/`. For local portal testing, use
`http://127.0.0.1:8000/staff/sign-in/` or
`http://127.0.0.1:8000/patient/sign-in/`. The synthetic accounts use the
password in `SYNTHETIC_TEST_PASSWORD`. Each staff account must enroll an
authenticator app on first sign-in, then sign out and sign in again to verify
the code. Patient MFA is optional. Local password-reset and account-setup
emails are printed to the runserver terminal.

The synthetic database path is separate from the repository's existing
`db.sqlite3`. The seed command refuses to run unless `DEBUG` and
`SYNTHETIC_DATA_ONLY` are both enabled.

## Test deployment prerequisites

No deployment has been performed. Before a Servercore Nairobi test deployment,
configure all of the following through the server environment and provider
console; do not commit secrets:

- The `portal.wrightshospital.com` DNS A record must point to the server's
  public IPv4 address before requesting HTTPS. Configure IPv6 correctly if an
  AAAA record exists; otherwise remove the stale record.
- `DJANGO_DEBUG=false`, a unique `SECRET_KEY` (at least 50 characters),
  `ALLOWED_HOSTS`, and `CSRF_TRUSTED_ORIGINS`.
- A Servercore PostgreSQL `DATABASE_URL`; production database connections
  require TLS.
- A separately generated `MFA_ENCRYPTION_KEY` for encrypting authenticator
  secrets at rest. Back it up securely; losing it makes enrolled authenticator
  secrets unreadable.
- SMTP settings (`EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`,
  `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS` or `EMAIL_USE_SSL`, and
  `DEFAULT_FROM_EMAIL`) for password-reset messages.
- A trusted-proxy count matching the actual reverse-proxy topology. Rate limits
  use Django's shared database cache in deployment; create its table with
  `python manage.py createcachetable`.
- HTTPS termination and automated database/object-storage backups with a
  tested restore procedure, all in the approved Nairobi region.

Production-style settings fail closed if required database, secret, or email
configuration is absent. Real patient data must remain disabled until the
required privacy, security, and clinical reviews are completed.

`requirements.txt` includes Gunicorn for WSGI hosting behind Nginx. Keep
`SYNTHETIC_DATA_ONLY=true` and `SITE_ENVIRONMENT_LABEL=Test system` for this
deployment. The synthetic-user seed command works with `DEBUG=false` only when
`ALLOW_SYNTHETIC_USER_SEEDING=true` is explicitly supplied for that one-time
command; do not leave that opt-in in the long-running service environment.
Supply `SYNTHETIC_TEST_PASSWORD` in the server's protected environment for the
seed command, never in Git or chat.

The public portal buttons remain disabled until the deployed HTTPS sign-in
routes have been verified. A test deployment is for synthetic data only and
must not be used for clinical care.
