# Security and privacy audit

Written for the engineers of InteractIQ and for a school's IT reviewer. Checked on 29 December 2026 against the source code and, where stated, the live database. No destructive test was run against live data.

## Result

An independent review of the previous release found no critical problem, 4 serious ones, 10 of medium weight, and 8 minor ones. All 22 are fixed, and each fix has a test that failed before it (`tests/test_security.py`). Three things remain for the owner to decide; see the end.

## Who can do what

| | Administrator | Teacher | Reviewer | Waiting or refused account |
|---|---|---|---|---|
| Create classrooms, record, upload | yes | yes | no | no |
| Open a classroom | all | own, or invited | invited | none |
| Change marks, materials, people | all | own, or invited as teacher | no | no |
| Correct voices, annotate | yes | yes | yes | no |
| Delete recordings | yes | own classrooms | no | no |
| Approve accounts, see the activity log | yes | no | no | no |

- **New accounts wait for approval.** They can open nothing until an administrator approves them or they accept an invitation. Before, everyone who registered became a teacher, and the first person became an administrator.
- **Nobody is added without agreeing.** A teacher invites an address, and that person accepts. The answer is the same for unknown addresses, so nobody can test who has an account.
- **The last administrator cannot be removed.**
- School administrators see totals only. Results of classes with fewer than 5 students are hidden.

## What was fixed

| Problem before | Now |
|---|---|
| A reviewer could replace or delete a recording | Changing needs teacher rights in that classroom |
| A tiny audio file could unpack to hours and fill memory and disk | Length is limited during conversion and checked before loading |
| A crafted PDF or Word file could exhaust the server | Documents are read in a separate process with limits on memory, time, and settings it can see |
| Anyone could send unlimited data without an account | Size limits, and access is checked before an upload is read |
| Error messages repeated what was typed, even a password | They name the field and the rule only |
| A link could sign a teacher into somebody else's account | The site shows whose link it is and asks first |
| A playlist renamed to `.mp4` could open other files | Only real media formats and local files are accepted |
| Missing settings switched the login off | Login is on unless it is switched off on purpose |
| No limit on login attempts | 10 per address and account in 5 minutes |
| Database errors could log names and transcripts | Values are never part of an error |
| Class audio stayed in the browser after cancelling or signing out | It is deleted. An interrupted recording can be uploaded or deleted |
| Text of a deleted document stayed in AI notes | Notes that quote it are deleted with it |
| Deleting could report success while the recording stayed in storage | It fails with a message, and the session stays visible |
| No browser protection headers | Content policy, no framing, no caching of answers |
| The public health page described the system | It says "ok". Details need an administrator |

## Checked on the live system (read only)

- All 32 tables have row-level security, checked again after migration 006. There is no policy that lets a browser write.
- With the public key, reading any table and writing to one is refused ("permission denied").
- The public key sees no storage bucket.
- Email addresses must be confirmed before a login works.
- Sign-up and password emails point to the current web address.
- The API listens on `127.0.0.1` only. SSH is the only open port.

## Known weaknesses in the packages

Checked against the public databases on 29 December 2026. The frontend has none. On the server, 3 of 84 Python packages have entries:

| Package | Entry | Why it was not updated now |
|---|---|---|
| `torch` 2.11.0 | PYSEC-2025-194, fixed in 2.13 | Only our own cached models are loaded. Updating needs a new accuracy and speed check |
| `pillow` 13.0.0 | CVE-2026-137940, no fixed version listed | InteractIQ never opens a user's picture with it |
| `setuptools` 78.1.0 | 3 entries, fixed in 84.1 | Used to install packages, not while the site runs |

I judged these by how InteractIQ uses the packages, not by reproducing the weaknesses. Update `torch` with the next planned release.

## How data is protected

- **Isolation.** Every request finds the classroom first and checks access before reading anything. The API connects to the database as its owner, so row-level security does not limit it. These checks are the real protection, and row-level security protects against direct use of the database keys.
- **Recordings** are never given out as links. The browser asks for up to one minute at a time, with a login, and the answer is not cached. Each listener is logged.
- **Activity log.** Deletions, changed marks, corrected voices, listening, and role changes are stored with who and when. The log contains ids only, never names of students, marks, or words.
- **AI** runs on the same server. Names from the class list are never put into a request. Words spoken in class, which can contain names, are.
- **Video** is off. An administrator must switch it on, and the teacher must choose it for each class. People are counted, not recognised, and the footage is deleted after counting.

## Keeping and deleting recordings

Recordings are kept until somebody deletes them. A tool removes old sound and video and keeps the reports. It shows what it would do first:

```bash
python -m classroom_analytics.api.retention --days 90
python -m classroom_analytics.api.retention --days 90 --apply
```

It is not scheduled, because how long to keep recordings of children is a decision for the school.

## Open points

1. **Name an administrator.** The only administrator on the live system is an automated test account. Put your confirmed login address in `INTERACTIQ_ADMIN_EMAIL` in `api.env` and restart the API. Then remove the test account.
2. **Decide how long recordings are kept**, and schedule the tool above.
3. **Legal review.** Consent forms, a data processing agreement, and the rules for recording children differ by country. This audit does not cover them.

## Known limits

- Login tokens are kept in the browser's local storage. The content policy makes stealing them hard, but a successful script attack could read them.
- A revoked login keeps working for up to 30 seconds.
- Limits on attempts are counted in memory and start again when the API restarts.
- Uploaded files are not scanned for viruses. They are never executed or given to other users.
- Nobody outside the project has tested the system for weaknesses. Do that before a contract with a school.
