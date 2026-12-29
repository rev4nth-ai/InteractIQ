# InteractIQ project audit

Audit date: 2026-12-22. This audit is based on the current repository and the live EC2 instance after the production-completion pass.

## Classification

### Completed and tested

| Feature | Evidence |
|---|---|
| Offline CPU VAD, ASR, ECAPA, custom clustering | existing pipeline and pytest suite |
| Teacher/student talk-time metrics and question heuristics | report payloads from live sessions |
| Session create/upload/analyze/status/report/delete | live EC2 workflows |
| Consent gate | upload without consent still returns 403 |
| Supabase PostgreSQL and private Storage | health checks and live object counts |
| Supabase Auth login, refresh, logout, profile | API and browser checks |
| Classroom RBAC and session isolation | unit tests and live teacher-B 403 |
| Application-table RLS | migration 002 applied; anonymous REST 401 |
| Server-generated PDF reports | live `%PDF` downloads, private Storage objects |
| Historical report retrieval after re-login | browser reopen of the short smoke report |
| Frontend protected routes | unauthenticated visit redirected to `/login` |

### Implemented but not fully validated

| Feature | Why |
|---|---|
| Live browser microphone capture in this pass | Backend upload/analyze path was validated with existing consented recordings |
| Optional video on classroom recordings | YuNet path works on a sample video; EC2 classroom uploads are audio-only |
| Self-service signup | API and UI exist; email confirmation is still required |
| Password-reset email delivery | recover endpoint exists; inbox delivery was not observed |
| Named Cloudflare tunnel / Elastic IP | documented only; no domain or network change was authorized |

### Pending external configuration

- Permanent domain or Elastic IP
- Apply `003_storage_policies.sql` in the Supabase SQL editor
- Human speaker/lesson labels if accuracy numbers are required

### Known limitations

- Speaker IDs are anonymous predictions.
- Lesson scores are lexical alignment indicators, not proof of learning.
- Face tracks are not identities and do not prove speaking.
- The public hostname is still a Quick Tunnel.
- The backend database-owner connection bypasses RLS, so API authorization remains mandatory.
- Legacy disk sessions created before auth are admin-only.

## Live deployment facts

- Public URL unchanged: `https://caribbean-specifies-vast-sentence.trycloudflare.com`
- Tunnel PID unchanged: `635`
- Auth required on the live API
- Video analysis remains disabled
- Credentials were not rotated
- Production recordings were not deleted
