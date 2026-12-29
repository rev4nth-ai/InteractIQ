# End-to-end validation

Date: 2026-12-22
Public URL: `https://caribbean-specifies-vast-sentence.trycloudflare.com`
EC2: `i-0ec087bd1b302eb78`

This report records workflows that were actually executed against the deployed API and the live UI. Unit tests alone were not treated as end-to-end proof.

## Deployment state during validation

- `interactiq-api`: active
- `interactiq-tunnel`: active, PID `635` unchanged
- Public health: `status=ok`, `auth_required=true`, database `supabase_postgresql`, storage ready, `video_analysis=false`
- Credentials were not rotated
- Tunnel was not restarted

## Authentication

A confirmed admin account was created through the Supabase admin API because self-service signup still requires email confirmation.

| Step | Result |
|---|---|
| Unauthenticated `GET /api/sessions` | 401 |
| Login | 200, role admin |
| `GET /api/auth/me` | 200, user id matched |
| Token refresh | 200 |
| Logout | 200 |
| Login again | 200 |
| Browser login | dashboard rendered after sign-in |
| Browser refresh of a completed report | report remained available |
| Browser sign-out | returned to `/login` |
| Browser sign-in again | historical report reopened |

## Short smoke workflow

Source recording: existing consented classroom WebM, duration 13.68 s.

| Step | Result |
|---|---|
| Create classroom | 200 |
| Create session with consent and lesson fields | 200 |
| Upload recording | 200, 220617 bytes |
| Analyze | completed |
| Processing duration | 5.31 s |
| Speakers | 2 anonymous predictions |
| Teacher talk / student talk | 6.243 s / 4.875 s |
| Questions | 2 |
| Lesson relevance | 0.0% because the smoke lesson terms did not match the greeting transcript |
| Server PDF | 200, 5716 bytes, `%PDF` header |
| Historical reopen after re-login | 200, status completed |
| Unauthenticated PDF | 401 |

The dashboard showed the same talk-time, speaker, question, uncertainty, and skipped-video values from the API.

## Longer classroom workflow

Source recording: existing 269.16 s classroom WebM titled around Artificial Intelligence and Machine Learning.

| Step | Result |
|---|---|
| Create session with consent and lesson concepts | 200 |
| Upload | 200 |
| Analyze | completed |
| Processing duration | 44.09 s |
| Speakers | 3 |
| Teacher talk / student talk | 150.699 s / 90.059 s |
| Questions | 6 |
| Lesson relevance | 55.72% |
| Server PDF | 200, 7938 bytes, `%PDF` header |

Real-time factor for this full pipeline run: `44.09 / 269.16 ≈ 0.16`. This is end-to-end processing time, not helper-function timing.

## Persistence

After the workflows:

| Store | Count |
|---|---|
| profiles | 2 |
| classrooms | 2 |
| classroom_sessions | 3 |
| generated_reports | 2 |
| Storage audio objects | 2 |
| Storage report objects | 4 |

Disk session directories were preserved. Nine earlier completed sessions remain on EC2 disk and are visible to the admin as legacy unowned sessions.

## Isolation

A second confirmed teacher account was created.

- Teacher B received 403 when reading the admin session
- Teacher B could not list the admin classroom
- Teacher B received 403 when attempting to change a user role
- Unauthenticated session read returned 401

## Not fully executed in the browser

The browser path covered login, protected dashboard, historical report, PDF button, refresh, logout, and re-login. A new live microphone recording was not captured in this browser session. The recording-to-report path was exercised by uploading existing consented classroom recordings through the authenticated API, which is the same backend path used after the UI finalizes a recording.

## Acceptance path status

Teacher/admin login → classroom create → upload → CPU processing → Supabase persistence → dashboard review → server PDF → logout/login → historical report: completed for the short and longer uploaded classroom recordings.
