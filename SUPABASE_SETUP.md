# Supabase setup for InteractIQ

Supabase is the primary database, private object store, and authentication provider. The Python backend remains the only component that talks to Supabase with privileged credentials. Heavy audio and video analysis stays on the CPU host.

Do not paste service-role keys into the frontend, Git, or chat logs. The secret key is accepted as `SUPABASE_SECRET_KEY` or `SUPABASE_SERVICE_ROLE_KEY`.

## What is required

| Variable | Used for |
|---|---|
| `INTERACTIQ_DATABASE_URL` | SQLAlchemy persistence through the session pooler |
| `SUPABASE_URL` | Auth and Storage |
| `SUPABASE_PUBLISHABLE_KEY` or `SUPABASE_ANON_KEY` | Auth signup/login/refresh |
| `SUPABASE_SECRET_KEY` or `SUPABASE_SERVICE_ROLE_KEY` | Backend Storage writes |
| `SUPABASE_JWT_SECRET` | HS256 fallback if a token is not signed with JWKS keys |
| `INTERACTIQ_REQUIRE_AUTH` | Force auth on or off |

Use the session pooler URI if the direct database host is unreachable from EC2. The backend adds `sslmode=require` for Supabase hosts.

Never put the secret key in `frontend/.env` or any `VITE_` variable.

## Schema

1. `db/migrations/001_interactiq_schema.sql` created the analytics tables and enabled RLS.
2. `db/migrations/002_auth_rls.sql` added profiles, classroom membership, ownership columns, and identity-based select policies.
3. `db/migrations/003_storage_policies.sql` is prepared for the SQL editor. The session-pooler role is not the owner of `storage.objects`.

Do not drop existing tables or reset the project.

## Storage buckets

Private buckets:

- `interactiq-audio`
- `interactiq-video`
- `interactiq-reports`

Do not make the buckets public. The backend stores object keys in PostgreSQL.

## Auth

The live project has email auth enabled and email confirmation required. FastAPI proxies signup, login, refresh, recover, and logout, then validates access tokens before resolving the local profile. The first profile created becomes admin.

Confirmation and password-reset emails use the Supabase Site URL. That value must be the public InteractIQ URL, not `http://localhost:3000`. Add these redirect URLs:

- `https://caribbean-specifies-vast-sentence.trycloudflare.com/**`
- `http://localhost:5173/**`
- `http://127.0.0.1:5173/**`

After changing the Site URL, request a new confirmation or reset email. Older emails still contain the previous redirect.

## Current status

The `ai-ready` project is connected. Auth is enabled on EC2. Application-table RLS policies are in place. Anonymous REST reads returned 401. Private buckets remain private. Secrets live only in private `.env` / `api.env` files.
