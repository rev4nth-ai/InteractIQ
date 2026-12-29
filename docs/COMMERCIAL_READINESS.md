# Commercial readiness

Written for the owner of InteractIQ, who decides when to offer it to schools. State on 29 December 2026.

## Short answer

InteractIQ is ready for **supervised pilots** in a few friendly schools. It is **not ready to be sold** without supervision. The software is mostly there. What is missing is proof in real classrooms, legal groundwork, and a permanent address.

## What stands in the way

Ordered by importance. The first four stop a sale.

| # | Blocker | What solves it | Who |
|---|---|---|---|
| 1 | **Accuracy in real school classrooms is unknown.** All tests used public recordings, mostly of a university | Record 10 real classes with consent, and check 5 minutes of each with the [annotation guide](HUMAN_ANNOTATION_GUIDE.md) | You, with teachers |
| 2 | **Consent and data protection.** The product records children | A lawyer for each country you sell in: consent forms, data processing agreement, how long recordings are kept | You |
| 3 | **The web address is temporary.** It changes when the server restarts | Buy a domain and set up a named Cloudflare tunnel ([steps](DEPLOYMENT.md)) | You, then an engineer for an hour |
| 4 | **Licences for commercial use.** Test recordings are for non-commercial use, and each model has its own licence | Have the licences of the speech, voice, and language models read before the first invoice | You |
| 5 | **One server, no spare.** If it stops, everybody waits. Recordings have no second copy unless private storage accepted them | Monitoring, daily backups, and a tested restore | Engineer |
| 6 | **The code exists only on one laptop and one server.** Nothing from this work is in Git | Commit it to a private repository | You decide |
| 7 | **No outside security test** | Commission one before the first contract | You |

## What a school can do today

| Step | State |
|---|---|
| Register, confirm the address, wait for approval | Works |
| Administrator approves accounts and sees problems, use, and activity | Works |
| Create a school, link classrooms, invite coordinators | Works |
| Create a classroom, invite colleagues, add a class list | Works |
| Record in the room, record an online lesson, or upload | Works. Recording in the browser was tested by software only, not in a classroom |
| Read the report, listen, correct the teacher or a voice | Works |
| Upload materials, ask questions, draft a quiz, check it, save it | Works |
| Enter marks or quiz answers, see progress, export | Works |
| Compare a class with its own earlier classes | Works |
| Students and parents log in | Not built, on purpose. It needs its own consent and privacy design |
| Emails for invitations or finished reports | Not built. The site shows invitations after login |
| Reports in other languages | Not built. English lessons only were tested |

## How many classes one server handles

One recording is analysed at a time. A 10-minute recording takes about 2 minutes, so a school day of about 100 class hours would fit into 24 hours of computing in theory. Plan for much less: classes end at the same time, and AI notes wait until all recordings are done. A sensible start is **one or two schools per server**, with up to 20 recorded hours a day.

To grow, move the analysis to a second machine and keep the website on the first. The design allows this, but it is not built.

## Billing

There is no billing, and no prices are proposed here. What exists is the basis for it: the administrator page counts recordings, class hours, and computing hours for each month and school.

When you choose a price model, this is what has to be added:

- A plan for each school, with a monthly allowance of class hours.
- A check of that allowance before an analysis starts.
- A payment provider. The site should store its customer number only, never card data.

## Before each pilot

1. Name an administrator on the server ([how](SECURITY_AUDIT.md#open-points)).
2. Collect written consent for sound. Leave video off.
3. Try the microphone in the room. Put it near the students, not at the teacher's desk.
4. After the first class, open the report and use **Is the right voice marked as the teacher?**
5. Check five minutes by ear. Do this before you show figures to a principal.

## What not to promise

- An accuracy percentage for a school that has not been checked.
- That it recognises individual students. It tells voices apart and does not know who they are.
- That it measures attention, understanding, or teaching quality. Only marks say something about learning.
- That a hand-raise count is complete. Hidden and distant students are missed.
