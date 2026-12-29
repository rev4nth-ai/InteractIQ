# How to check a class by ear

Written for teachers and evaluators who listen to a recorded class to find out how accurate its InteractIQ report is. No technical knowledge is needed.

## Why this matters

The report is made by software. Nobody knows how accurate it is for *your* classrooms until a person listens to part of a class and writes down who really spoke. Five careful minutes are enough for a first figure. Without this step, no accuracy percentage should be quoted to anyone.

## Before you start

- Use headphones in a private place. The recording can contain children's voices.
- You need access to the classroom in InteractIQ. Every time someone listens, the administrator's activity log records who and when.
- Do not write real names of students. Use the labels on the page: Student 1, Student 2, and so on.

## Step by step

1. Open the report of the class and choose **Check the accuracy**.
2. Choose **Start blank**. This gives the most honest figure. "Start from the automated result" is faster, but people overlook speech that the software missed, so the figure looks better than it is.
3. Enter your initials. In "Checked from" and "Checked until", enter the part you will do, for example `10:00` and `15:00`. Pick a part where students speak.
4. The page shows 30 seconds at a time as a picture of loudness. Press **Play** and listen.
5. Drag over the picture where one person speaks. A coloured bar appears. Choose who it is.
6. Type what is said, word for word, including short words such as "um". Skip this step if you only want to check who speaks.
7. Go to the next 30 seconds with **Later**. Leave silence unmarked.
8. In the list of questions, mark each one as "A real question" or "Not a question". Add questions that are missing.
9. At the end, tick the two boxes only if they are true, and choose **Save as verified**.

The report then shows how much teacher and student speech was recognised. Your annotation never changes the report itself.

## Rules for difficult moments

| What you hear | What to mark |
|---|---|
| Two or more people at once | One turn, "Several people at once" |
| You cannot tell who it is | "Cannot tell who" |
| You know who it is, but not the words | The person, and tick "Words cannot be understood" |
| A short "yes" from a student | A turn, even if it lasts half a second |
| The whole class answers together | "Several people at once" |
| A pause of a second in one person's talk | Keep it in the same turn |
| A video or loudspeaker | "Cannot tell who" |

Turns cannot overlap. If you mark one across another, the older one is cut shorter.

## Keys that save time

| Key | What it does |
|---|---|
| Space | Play or stop |
| ← and → | Two seconds back or forward |
| N | New turn at the line |
| X | Cut the turn at the line |
| [ and ] | Move the start or end of the chosen turn to the line |
| T, 1 to 9 | The chosen turn is the teacher, or student 1 to 9 |

## Saving, sharing, and changing your mind

- **Save draft** keeps your work without scoring it.
- A verified annotation is never lost. If somebody saves another one, the earlier one stays on the server.
- **Export JSON** makes a file that InteractIQ can read again. **Export CSV** makes a table for a spreadsheet. Both contain what was said in class, so treat them like the recording.

## What the figures mean

| Figure | Meaning |
|---|---|
| Student speech recognised as a student | Of the time students really spoke, the part the report gave to students |
| Teacher speech recognised as the teacher | The same for the teacher |
| Student answers of two seconds or less | How many short answers were found. These are the easiest to lose |
| Speech time wrong in any way | Time that was missed, invented, or given to the wrong voice, compared with all speech |
| Words wrong, missing, or added | Compared with your text. Capital letters and punctuation do not matter |

The figures describe this part of this class. To say something about a school, check several classes with different teachers, rooms, and subjects. Ten parts of five minutes from ten classes say more than one full hour from one class.

## For the technical team

- Annotations are stored in `analysis/<session>/ground_truth.json`, apart from `result.json`, which is never written again.
- **Analyse again** on the report makes a separate session with the same recording and a copy of the annotation. Use it to compare software versions.
- From the command line:

```bash
classroom-analytics score-annotation result.json annotation.json
classroom-analytics score-transcript result.json transcript.vtt --start 390 --end 990
```

- The first command uses an annotation from the page. The second uses any transcript with speaker names, such as `TEACHER:` and `STUDENT:`.
- Who spoke is scored with 0.25 s of tolerance at every edge. Code: `pipeline/accuracy_eval.py`, `pipeline/transcript_eval.py`.
- Label files for the older `eval` command are described in [ANNOTATION_GUIDE.md](ANNOTATION_GUIDE.md).
