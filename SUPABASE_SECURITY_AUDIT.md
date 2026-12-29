# Supabase security audit

Date: 2026-12-22
Project: `ai-ready` (`cclevjxbvdjdazdwlezm`)

This audit records live checks against the running Supabase project. It does not rotate credentials and it does not reset the project.

## Access model

The FastAPI backend is the only application writer. It connects to PostgreSQL through the session pooler as the database owner and therefore bypasses RLS. Browser clients must not use the database or Storage directly. Authorization for classroom data is enforced in FastAPI on every protected route.

The service-role / secret key is loaded only by the backend environment. A search of `frontend/` found no `SUPABASE_SECRET_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, or `sb_secret` values.

## Schema and RLS

Migration `db/migrations/002_auth_rls.sql` was applied without dropping data.

| Table | RLS | Policy count | Notes |
|---|---|---|---|
| profiles | enabled | 1 | Users can select their own row; admins can select all |
| classrooms | enabled | 1 | Owner or classroom member |
| classroom_members | enabled | 1 | Self or classroom member |
| classroom_sessions | enabled | 1 | Owner, assigned teacher/reviewer/admin, or platform admin |
| recording_metadata | enabled | 1 | Same session rule |
| speaker_profiles | enabled | 1 | Same session rule |
| speaker_embeddings | enabled | 1 | Same session rule |
| transcript_segments | enabled | 1 | Same session rule |
| speaker_attributions | enabled | 1 | Same session rule |
| detected_questions | enabled | 1 | Same session rule |
| talk_time_metrics | enabled | 1 | Same session rule |
| learning_effectiveness_metrics | enabled | 1 | Same session rule |
| video_analysis | enabled | 1 | Same session rule |
| processing_jobs | enabled | 1 | Same session rule |
| generated_reports | enabled | 1 | Same session rule |
| speaker_corrections | enabled | 1 | Same session rule |

No INSERT/UPDATE/DELETE policies are granted to `anon` or `authenticated`. Client writes stay closed.

Students may read classroom membership rows they belong to. Session child tables remain limited to owners, assigned teachers/reviewers, and admins. The API additionally denies students access to private session recordings and analytics.

## Live anonymous REST checks

Using the publishable key against `/rest/v1/`:

| Table | HTTP status |
|---|---|
| profiles | 401 |
| classrooms | 401 |
| classroom_sessions | 401 |
| recording_metadata | 401 |
| speaker_profiles | 401 |
| transcript_segments | 401 |
| generated_reports | 401 |
| speaker_corrections | 401 |

Unauthenticated FastAPI access after auth enablement:

- `GET /api/sessions` → 401
- `GET /api/sessions/{id}/report.pdf` → 401

## Storage

Buckets remain private:

- `interactiq-audio` public=false
- `interactiq-video` public=false
- `interactiq-reports` public=false

After the end-to-end run, Storage contained 2 audio objects and 4 report objects.

Anonymous Storage probes with the publishable key:

- list `interactiq-reports` → HTTP 200, 0 objects visible
- download `interactiq-reports/.../report.pdf` → HTTP 400
- list `interactiq-audio` → HTTP 200, 0 objects visible
- download audio object → HTTP 400

`storage.objects` currently has RLS enabled and zero policies. That default-deny state is what blocked anonymous reads.

Migration `db/migrations/003_storage_policies.sql` was prepared to add an explicit restrictive deny policy. Applying it through the session-pooler role failed with `must be owner of table objects`. That change remains pending in the Supabase SQL editor, which runs as a privileged role. Until then, the buckets stay private and unpolicied, which is deny-by-default for client roles.

## Application authorization tests

Automated tests in `tests/test_auth_rbac.py` cover:

- auth stays off when Supabase is not configured, so local pytest remains open
- unauthenticated requests are rejected when `INTERACTIQ_REQUIRE_AUTH=1`
- invalid tokens return 401
- teacher B cannot read teacher A's session
- students cannot open private sessions or create classrooms
- legacy unowned sessions are admin-only

Live EC2 checks:

- first confirmed user became admin
- second confirmed user became teacher
- teacher B received 403 for the admin session
- teacher B could not list the admin classroom
- teacher B received 403 when attempting to change a role
- admin could list users

## Residual risks

- Backend database-owner access bypasses RLS. A missing API check would be a real leak. Current protected routes call session/classroom access helpers.
- Storage deny policies could not be installed with the pooler role.
- Legacy disk sessions created before auth have no owner and are visible only to admins.
- Email confirmation is still required for self-service signup because `mailer_autoconfirm` was not changed.
- The current public hostname is still a Quick Tunnel.

## Actions not taken

- Credentials were not rotated.
- The Supabase project was not reset.
- Production recordings were not deleted.
- No public bucket or public table policy was added.
