# InteractIQ testing report

Date: 2026-12-22

This report records commands that were actually run. It does not certify diarization accuracy or learning outcomes.

## Local automated tests

Command:

```text
.\.venv\Scripts\python.exe -m pytest -q
```

Result: `208 passed in 9.20s`

The previous baseline was 198 backend tests. The suite now also covers:

- `tests/test_auth_rbac.py`: auth-off local mode, 401 without token, invalid token, teacher isolation, student denial, admin access to legacy sessions
- `tests/test_pdf_and_video.py`: server PDF magic bytes, PDF endpoint 409 before completion, video missing-file path
- existing intelligence, consent, classroom, and persistence tests

Frontend command:

```text
npm test
```

Result: `5 files, 18 tests passed`

Frontend build:

```text
npm run build
```

Result: TypeScript check passed and Vite production build completed.

## Live EC2 and Supabase checks

- Public health after deploy: `auth_required=true`, database `supabase_postgresql`, storage ready
- Tunnel PID remained `635`
- Unauthenticated session list: 401
- Short recording-to-PDF workflow: completed
- Longer 269.16 s recording-to-PDF workflow: completed in 44.09 s
- Teacher isolation: 403 across users
- Anonymous REST table reads: 401
- Anonymous Storage list/download of private objects: blocked
- YuNet video validation on a 4 s sample: 4 face detections, speaking_proven=false
- Browser login, protected report, refresh persistence, logout, and re-login: completed

See `END_TO_END_VALIDATION.md`, `SUPABASE_SECURITY_AUDIT.md`, `VIDEO_VALIDATION_REPORT.md`, and `SPEAKER_VALIDATION_REPORT.md`.

## Not claimed

- Human ground-truth speaker accuracy
- Live browser microphone capture in this validation pass
- Permanent domain or Elastic IP cutover
- Storage policy install through the pooler role

## Known limitations

- Speaker IDs remain anonymous predictions.
- Lesson scores are lexical alignment indicators.
- The public hostname is still a Cloudflare Quick Tunnel.
- Self-service signup still depends on email confirmation.
- Video analysis remains disabled in production because current classroom uploads are audio-only.
