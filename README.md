# Sandpiper Support Ops Tool

Single-page ops tool for resolving billing disputes: searchable customer list + customer detail panel with Zendesk tickets.

## Prereqs

- Python 3.10+
- Install Python deps: `python3 -m pip install -r requirements.txt`

## Environment

Postgres (pick one):

- `DATABASE_URL` (recommended), e.g. `postgres://user:pass@host:5432/dbname`
- Or standard `psql` env vars (`PGHOST`, `PGUSER`, `PGPASSWORD`, `PGDATABASE`, etc.)

Zendesk (optional; tickets will show an error if not configured):

- `ZENDESK_SUBDOMAIN` (e.g. `yourcompany` for `https://yourcompany.zendesk.com`)
- `ZENDESK_EMAIL`
- `ZENDESK_API_TOKEN`

## Run

```bash
python3 -m sandpiper_support
```

Then open `http://127.0.0.1:8000`.

## Deploy (easiest)

Use a Docker-based platform (Render / Railway / Fly.io):

- Set environment variables: `DATABASE_URL`, `ZENDESK_SUBDOMAIN`, `ZENDESK_EMAIL`, `ZENDESK_API_TOKEN`
- Deploy using the included `Dockerfile` (it runs `python -m sandpiper_support` and listens on `PORT`)

## Database schema

This app expects a `customers` table with:

`id, name, email, age, account_status, amount_owed, reimbursed, created_at`
