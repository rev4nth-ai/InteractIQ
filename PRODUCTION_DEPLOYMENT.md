# Production deployment

## Current production shape

- EC2 instance: `i-0ec087bd1b302eb78`
- Region: `ap-south-1`
- App root used by systemd: `/home/ubuntu/interactiq/web`
- Data directory: `/home/ubuntu/interactiq-data/sessions`
- API: `interactiq-api.service` on `127.0.0.1:8000`
- Public path: Cloudflare Quick Tunnel `interactiq-tunnel.service`
- Current public URL: `https://caribbean-specifies-vast-sentence.trycloudflare.com`
- Database: Supabase PostgreSQL through the session pooler
- Storage: private buckets `interactiq-audio`, `interactiq-video`, `interactiq-reports`

## What this pass changed on the host

- Deployed auth, RBAC, PDF, and YuNet video files into `/home/ubuntu/interactiq/web`
- Installed `PyJWT`, `reportlab`, and `opencv-python-headless` in `/home/ubuntu/interactiq/.venv`
- Set `INTERACTIQ_REQUIRE_AUTH=1` in `/home/ubuntu/interactiq/api.env`
- Restarted only `interactiq-api`
- Left tunnel PID `635` unchanged

## Routine deploy rules

1. Do not commit or push unless the owner asks.
2. Do not rotate Supabase credentials as part of a routine deploy.
3. Do not restart `interactiq-tunnel` unless an approved hostname change requires it.
4. Restart only `interactiq-api` after code or env changes.
5. Confirm `/api/health` locally and on the current public URL.
6. Confirm the tunnel PID did not change.

## Health checks

`GET /api/health` now reports:

- database readiness
- storage readiness
- video flag
- `auth_required`

Protected routes require `Authorization: Bearer <access_token>` while auth is enabled.

## Secrets

Keep secrets in `/home/ubuntu/interactiq/api.env` with mode 600. Do not put the service-role key in the frontend. The admin test account created for validation is stored only in private host/local env files, not in Git.

## Permanent hostname

See `DOMAIN_DEPLOYMENT_GUIDE.md`. No Elastic IP, security-group, DNS, or named-tunnel change was made.
