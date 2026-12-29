# Implementation roadmap

Work proceeds on the existing architecture. Custom diarization stays in place.

## Completed in this pass

1. Repository, EC2, and Supabase audit against the running system.
2. Supabase Auth signup, login, logout, refresh, recover, JWT validation, and profile retrieval.
3. Classroom-level RBAC for admin, teacher, student, and reviewer.
4. RLS policies on application tables and live anonymous-access checks.
5. Server-generated PDF reports stored privately and downloaded through the authenticated API.
6. CPU OpenCV/YuNet video path validated and left optional.
7. Authenticated EC2 recording-to-report validation for a short and a longer classroom recording.
8. Frontend login, registration, password reset, profile, logout, and protected routes.
9. Regression tests and production documentation.

## Pending external configuration

- Permanent hostname: owner must provide a domain/Cloudflare access or approve Elastic IP plus ports 80/443.
- Storage restrictive policy: apply `db/migrations/003_storage_policies.sql` in the Supabase SQL editor.
- Self-service signup confirmation: email confirmation remains enabled.
- Human ground-truth labels for speaker accuracy.

## Out of scope unless separately approved

- Ready-made diarization libraries
- GPU-only dependencies
- Mandatory cloud speech APIs
- Facial recognition
- Claiming verified student identities or proven learning outcomes
- Credential rotation
- Restarting the current Quick Tunnel
