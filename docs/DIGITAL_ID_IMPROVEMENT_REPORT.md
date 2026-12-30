# Digital ID report: what was wrong, what changed, what was measured

Written for the project owner and engineers. 30 December 2026. Released to the server on 30 December 2026 at 07:24 UTC.

The starting point was the report of a 72-minute public MIT class, session `df162928…`. MIT publishes a transcript of it that names the teacher, so every step could be checked against 10,964 reference words.

## In short

| Digital ID class | Report of 30 December | Now |
|---|---|---|
| Teacher's words credited to the teacher | 97.2% | **98.6%** |
| Students' words credited to a student | 98.5% | 98.5% |
| Words called "student" that were | 85.9% | **88.8%** |
| Student voices told apart | 4, one of them not a person | **at least 11** |
| Questions counted, and how many were wrong | 112, 37 wrong | **100, 26 wrong** |
| Linked replies that were right | 13 of 22 | **13 of 15** |
| Real replies missed | 2 of 15 | 4 of 17 |
| Student replies of 1 to 3 words credited | **5 of 9** | 3 of 9 |
| Teacher talk in the summary and in the table | 2488.3 s and 2499.3 s | the same everywhere |
| Lesson relevance without a plan | 0.0% | "Lesson objectives not configured" |
| Pages in the PDF | 68 | 48, with a summary first |

**What got worse:** very short student replies. Pieces that fit nobody clearly are now called unclear instead of being guessed.

These are figures for one public class with good sound. Nobody has checked a real school class by ear yet.

## Root causes

1. **"Student S4" was not a student.** Its 134 turns were mostly the teacher's own "um", "uh", and "I mean". Such sounds have a different voice print, so they formed a group of their own. Of its words that could be matched, 122 were the teacher's and 46 a student's. It also produced 19 of the 40 "student replies".
2. **"Student S1" (611 s) was about nine people.** The check for mixed groups compares two halves. Half of a mix of many people sounds like the other half, so nothing was split. This only happens in long recordings: ten minutes of the same class gave 8 to 10 voices.
3. **Two parts of the report calculated talk time differently.** The summary was scaled to fit the speech detector, the table was not.
4. **No lesson plan was treated as zero.** Every turn was "unclear", and the relevance formula turned that into 0.0%.
5. **Questions:** statements that begin with "when" or "what" were counted, questions cut by an "um" counted twice, and questions quoted in a story counted as asked.
6. **Replies:** when the teacher asked two questions in a row, one answer was linked to both.
7. **Every voice was marked uncertain**, so the mark helped nobody.
8. **The teacher's microphone** was active for 3% of the time and did not hold the voice of the class (similarity 0.16, 0.55 is needed). That is expected here, because the class was played from a video. The report only said "not confident enough".

## What changed

| Area | Change | Code | How it was checked |
|---|---|---|---|
| Merged students | Groups are checked by whole turns and split when the turns do not sound like one person | `pipeline/voice_turns.py` | Forced on the teacher's voice of 8 classes: 0 of 8 were split. Student turns stayed whole as often as before (86.0% and 85.6%) |
| Short sounds | A group without any long turn, whose turns do not sound alike, is dissolved. Each piece joins a voice it clearly fits, stays with "students not told apart", or becomes unclear. The voices before and after add a small bonus and never decide alone | same | Table above |
| Confidence | Each turn gets the share of similar turns whose role was right on 8 classes: 99, 95, 88, 77, or 60% | same | On 4 unseen classes: 242 of 242 right at the top level, 24 of 26 in the middle, 1 of 5 at the bottom |
| Doubts | A voice is marked only with a reason, such as "may be several people" or "sounds like Student S9" | `speaker_intelligence.py` | Tests |
| One account of time | Every second belongs to teacher, students, other voices, overlap, unclear, or silence. The report checks itself and warns | `accounting.py`, `metrics.py` | Tests. Older reports are recalculated when opened. Their files stay as they are |
| Questions | Statements, cut, and quoted questions are handled. Nine purposes, such as "checks a fact" or "running the class" | `questions.py`, `question_kinds.py` | See below |
| Replies | One of seven outcomes for every teacher question, with the reason. The window is a setting, `INTERACTIQ_REPLY_WINDOW_S` | `replies.py` | Windows from 3 to 15 s were compared. 8 s stays |
| Lesson plan | Can be added or changed after the class, without a new analysis. Five separate observations for each concept, with times and quotes | `lesson_analytics.py`, `lesson_evidence.py` | Tests |
| Comparison by meaning | The local embedding model finds other words for a topic. "How do you cryptographically hash a person?" is now linked to the objective on public keys | `api/lesson_meaning.py` | See below |
| Participation | Longest turn, questions, replies, who spoke when, who spoke after whom, neutral descriptions | `participation.py` | Tests |
| Corrections | A reviewer can change the text and voice of a turn, reject, sort, or confirm a question, and mark a reply | `word_corrections.py` | Tests. `result.json` is never changed |
| Benchmark | `classroom-analytics benchmark manifest.json` scores many classes at once | `benchmark.py` | Used for this report |
| Report page | New sections, and 40 KB instead of 459 KB before it appears. The charts load afterwards | `frontend/src/report/` | Page tests, looked at in a browser |
| PDF | Summary, one account of time, timeline by voice, purposes, evidence, limits | `api/pdf_report.py`, `report_summary.py` | Tests, looked at |

No table, setting, or existing route was removed. No database migration is needed. One route is new: `POST /api/sessions/{id}/lesson`.

## Measurements on several classes

Against MIT's official transcripts. Seven classes (2.2 hours, with the Digital ID class) were used to choose limits. Four others were chosen by title, with minutes 20 to 30 fixed in advance, and run once after the voice method was final.

| | Seven classes, before | now | Four unseen, before | now |
|---|---|---|---|---|
| Teacher's words credited to the teacher | 97.4% | 98.1% | 99.5% | 99.6% |
| Students' words credited to a student | 97.7% | 97.6% | 98.8% | 98.7% |
| Words called "student" that were | 84.9% | 86.4% | 89.7% | 90.4% |
| Questions: right of those counted | 68% | 73% | 76% | 82% |
| Questions: found of those asked | 69% | 69% | 75% | 73% |
| Linked replies that were right | 60% | 70% | 4 of 5 | 4 of 5 |
| Replies found | 74% | 70% | 4 of 7 | 4 of 7 |
| Student replies of 1 to 3 words credited | 14 of 30 | 11 of 30 | 1 of 3 | 0 of 3 |
| Words with an unclear voice | 54 | 134 | 3 | 13 |
| Word errors, not changed in this round | 15.6% | 15.6% | 9.9% | 9.9% |

How to read this:

- **Most of the gain is in the long recording.** Ten-minute parts were already good and hardly changed.
- Two small question rules were added after the unseen classes had been read. Before that, 78% of their counted questions were right, not 82%.
- "Before" uses the old results with the new reply rule. With the old rule, 57% of links were right.
- Some "wrong" questions are real ones that the editor of the transcript ended with a full stop.
- The transcripts call every student "AUDIENCE". **Whether two students are told apart correctly cannot be measured with them.**

Two more unseen classes show a limit. In one, a student presents and the teacher says nothing. In the other, three instructors teach together and no student speaks. InteractIQ always names exactly one teacher, so both came out wrong, before and now. Both reports say that the choice is unsure.

**Purposes of questions.** I labelled 69 questions of the unseen classes without seeing the program's answer. It agreed on 50 (72%), and on 66 (96%) for "expects an answer or not". These are one engineer's labels, not a teacher's.

**Meaning.** Plans for six classes were written from their course pages. A similarity of 0.46 linked 31% of a class's own passages and 1.5% of passages from other classes. Nobody has labelled the passages, so this shows separation, not accuracy. For a phonetics lesson the model found nothing beyond the words. On the full Digital ID class with a plan, it raised the on-topic share from 38% to 59%. Some of these turns are only small talk near the topic, so read the share as generous. A similar meaning never counts as a concept that was said: "zero knowledge proof" stays "not heard".

## Speed

On the server (2 vCPU, 8 GB), at normal priority, with the new code in a temporary folder:

| Length of class | Time | Share of the length | Transcribing | Voice prints | Grouping voices | Most memory |
|---|---|---|---|---|---|---|
| 5 min | 63 s | 0.21 | 38 s | 18 s | 0.3 s | 2.2 GB |
| 10 min | 120 s | 0.20 | 75 s | 36 s | 0.6 s | 2.3 GB |
| 40 min | 468 s | 0.19 | 306 s | 139 s | 1.5 s | 2.4 GB |
| 72 min | 842 s | 0.19 | 549 s | 250 s | 3.2 s | 3.2 GB |

About 1.25 of the 2 processor cores were busy. The same 72 minutes took 840 s with the version before, so the new voice checks cost nothing that can be measured.

Speed was not the aim of this round, and no accuracy was traded for it. Memory grows with the length of the class, so a class of several hours needs a test first. The comparison by meaning runs afterwards and takes about 84 s for 72 minutes, only when a lesson plan exists.

## Tests

| | Before | Now |
|---|---|---|
| Backend | 574 passed, 1 skipped | 660 passed, 1 skipped. On the server: 661 passed |
| Frontend | 54 passed | 58 passed |
| Type check and production build | passed | passed |

The project has no separate linter. One old check changed on purpose: the PDF test expected the internal name `student_question`. The PDF now uses plain words, and the test checks those.

## Known limits

1. Student replies of one to three words: about a third are credited to a student.
2. About a quarter of counted questions are not questions in the official transcripts, and about three in ten are missed.
3. Exactly one teacher is named. For team teaching, set a second voice to "Teacher" under "Correct the voices".
4. Overlapping speech cannot be separated with one microphone. It is counted as unclear.
5. Confidence says how sure "teacher or student" is. It says nothing about which student.
6. Reported by nobody yet: a real school class, younger students, a fixed classroom microphone, or another language.

## Next

1. **Analyse the Digital ID class again** with the button on its report. Old reports already show consistent figures, but the better voices need a new analysis.
2. **Record one real class and check five minutes by ear** with the [annotation guide](HUMAN_ANNOTATION_GUIDE.md). Without this, no accuracy figure for a school exists.
3. Put a second microphone near the students. Short replies are mostly a problem of sound, not of rules.
4. Then allow several teachers, or none, for a class.

## Going back

The version before is kept on the server as `backups/web-20261230T072157Z`. The command to restore it is in [DEPLOYMENT.md](DEPLOYMENT.md). No database change was made, and reports stay readable by the old version.
