# InteractIQ EC2 deployment report

Date: 2026-12-23

The verified Phase 2 changes were deployed to the existing InteractIQ EC2 host. The Cloudflare Quick Tunnel was left running. The public hostname did not change.

## Target

| Item | Value |
| --- | --- |
| Instance | existing `i-0ec087bd1b302eb78` |
| App root | `/home/ubuntu/interactiq/web` |
| Data | `/home/ubuntu/interactiq-data/sessions` |
| API bind | `127.0.0.1:8000` |
| Public URL | `https://yield-ships-coupon-dressing.trycloudflare.com` |
| Tunnel PID before and after | `636` |

No new server was created. The instance was not rebooted. The production environment file was preserved. Secrets were not printed.

## Pre-deploy checks

- SSH succeeded.
- Disk: 12% used, 85 GB free.
- Memory: 30 GiB total, about 29 GiB available.
- `interactiq-api` and `interactiq-tunnel` were active.
- Local and public `/api/health` returned `ok`.
- Database and private storage were ready.
- Current deployed tree did not yet contain the voiced-duration gate or ground-truth module.
- Backup created: `/home/ubuntu/interactiq/backups/web-20261223T080545Z`

## What was deployed

Application code, tests, frontend source, the locally built frontend `dist`, and migration `db/migrations/004_ground_truth.sql`.

The production environment file was not in the deploy archive and was not overwritten.

EC2 has no Node/npm, so the frontend was tested and built on the workstation, then the built `dist` was installed. Production chunks:

- main `index-CnuqzPZR.js`: 329.60 kB
- `ReportPage-NL7vzeFF.js`: 453.47 kB

The previous single production chunk of about 790.65 kB is no longer served.

## Tests before restart

On EC2:

```text
/home/ubuntu/interactiq/.venv/bin/pytest -q --tb=line
```

First collection failed because `pypdf` was missing. `pypdf` was installed into the virtualenv as a test dependency. The suite then reported **252 passed** in 9.70 s.

On the workstation:

```text
.venv\Scripts\python.exe -m pytest -q --tb=line
```

**252 passed** in 11.73 s.

```text
cd frontend
npm test
npm run build
```

**6 files, 20 tests passed.** The production build succeeded with no 500 kB chunk warning.

## Migration

`004_ground_truth.sql` was applied after the code and frontend were in place. It creates `ground_truth_annotations` if missing, enables RLS, and adds a select policy. Existing session rows were preserved: 6 classroom session rows remained after the migration.

No destructive SQL was run.

## Restart

Only `interactiq-api` was restarted. The tunnel PID stayed `636`.

After restart:

- local `/api/health`: ok
- public `/api/health`: ok
- public `/`: 200
- public split frontend assets: 200
- database ready, storage ready, auth required
- API still bound to localhost

## Public smoke test

A 20 s clip from the consented class WAV was used against the public URL.

| Check | Result |
| --- | --- |
| Health | 200 |
| Login | 200 |
| Session create without consent, then upload | 403 |
| Consented session create | 200 |
| Upload | 200 |
| Analyze | completed, `report_ready` |
| Report | 200 |
| Accuracy withheld without verified ground truth | yes |
| Speaker correction | 200 |
| Ground-truth draft save | 200, not scored |
| Existing original report | 200, accuracy withheld |
| Session delete | 200, later lookup 404 |
| Health after smoke | 200 |

A second probe session confirmed Supabase persistence before deletion:

- recording metadata, transcript attributions, questions, talk time, lesson metrics, report, processing job
- 1 speaker-correction row
- ground-truth status `draft`

After deletion, those probe rows were gone and the original classroom session remained.

Private audio and reviewed-report objects for the smoke sessions were deleted with HTTP 200. Deleting a missing `report.pdf` object returned HTTP 400 because the smoke path never requested a PDF. That did not block session deletion.

## Existing report and original predictions

The original session report still loads. Its stored `result.json` checksum remained `d81ae5dea85527b7ded259c948c3d6864baca093d12dcd300f972a4e114f418e`. No ground-truth file was written onto that session during verification.

The report UI showed speaker confidence, withheld accuracy, lesson evidence, skipped video status, and the annotation draft editor.

## Performance on the deployed code

The updated full pipeline was run on the EC2 CPU host against copies of the 373.26 s WAVs. Details are in `INTERACTIQ_ACCURACY_BENCHMARK.md`. Pipeline wall time before report generation was 63.30 s, RTF 0.170. Peak child RSS was 2168.2 MB.

## Rollback

If the deployed API had failed health or smoke checks, the application tree would have been restored from `/home/ubuntu/interactiq/backups/web-20261223T080545Z`, `interactiq-api` restarted, and the environment file, recordings, reports, and tunnel left unchanged. Rollback was not required.

## Remaining deployment notes

- The public hostname is still the current Quick Tunnel URL.
- The tunnel was not restarted.
- Video analysis remains disabled.
- Accuracy percentages remain withheld until a human verifies annotations.
