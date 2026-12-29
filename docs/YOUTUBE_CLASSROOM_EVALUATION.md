# Evaluation on public classroom recordings

Written for the owner and engineers of InteractIQ. Measured on 29 December 2026 on the server (2 vCPU, 8 GB, no GPU).

## Result in short

Twelve public classes were analysed, 10 minutes of each. In eleven of them the published transcript names the speakers, so the report could be checked word by word.

| | Released version before | New version |
|---|---|---|
| Right person marked as the teacher | 11 of 12 | 12 of 12 |
| Teacher's words credited to the teacher | | 97% of 11,014 |
| Students' words credited to a student | | 94% of 6,512 |
| Time for 10 minutes of sound | about 4.4 minutes | about 2 minutes |

**These figures describe public, mostly university recordings with good microphones.** They do not show how accurate InteractIQ is in your classrooms. No person has checked any recording by ear for this project yet.

What still goes wrong most often: student replies of one to three words, questions, and noisy group work.

## The recordings

All were found on YouTube, and their files were taken from the publisher or its Internet Archive copy. **Nothing was downloaded from YouTube for this evaluation.** For the first nine classes, a part was picked with the help of the transcript, before any analysis. For `fresh1` to `fresh3`, minutes 20 to 30 were fixed without looking.

| Name | Class | Length, part used | Why |
|---|---|---|---|
| `digid` | [MIT 15.S12, Session 23: Digital ID](https://www.youtube.com/watch?v=W06Le8fw0vU) | 74 min, 6:30 to 16:30 | Lively discussion, many adult students |
| `tables` | [MIT 20.219, Day 2 Part 1](https://www.youtube.com/watch?v=rCG6r6gotZQ) | 36 min, 25:00 to 35:00 | Noisy group work with children |
| `poverty` | [MIT 14.73, Lecture 1](https://www.youtube.com/watch?v=K2LvCx8H0OU) | 35 min, 18:00 to 28:00 | Lecture, hardly any students |
| `roughcuts` | [MIT 20.219, Day 10 Part 2](https://www.youtube.com/watch?v=kQnA60blp6o) | 51 min, 38:00 to 48:00 | Students talk more than the teacher |
| `nptel` | [NPTEL Real Analysis, Lecture 3](https://www.youtube.com/watch?v=V_xMloDlD4o), IIT Madras | 52 min, 10:00 to 20:00 | Indian English, distant students, blackboard |
| `payments` | [MIT 15.S12, Session 14](https://www.youtube.com/watch?v=_Ycy0Dy-B1c) | 79 min, 32:30 to 42:30 | Students speak 78% of the words |
| `ling` | [MIT 24.900, Lecture 3](https://www.youtube.com/watch?v=NfD6QNY6Zzg) | 68 min, 37:00 to 47:00 | Many short replies |
| `deep` | [MIT 15.773, Lecture 10](https://www.youtube.com/watch?v=d-tngNnaG4U) | 78 min, 18:30 to 28:30 | Fast speech, technical words |
| `studies` | [MIT 24.912, Lecture 26 Part 2](https://www.youtube.com/watch?v=f9YGQZVxJ9I) | 40 min, 29:30 to 39:30 | Seminar with side talk |
| `fresh1` | [MIT 15.S12, Session 5](https://www.youtube.com/watch?v=zGDTt9Q3vyM) | 77 min, 20:00 to 30:00 | Final check |
| `fresh2` | [MIT 24.900, Lecture 10](https://www.youtube.com/watch?v=qb1U3_Q-7o8) | 67 min, 20:00 to 30:00 | Final check |
| `fresh3` | [MIT 15.773, Lecture 3](https://www.youtube.com/watch?v=8QuyDcMIdRc) | 77 min, 20:00 to 30:00 | Final check |

All are in English. Course pages: `https://ocw.mit.edu/courses/`.

### Permission

- MIT OpenCourseWare and NPTEL publish under **CC BY-NC-SA**: use with credit, not for commercial purposes, share alike. MIT also excludes training commercial AI with its material. The recordings were used here to measure and to choose settings. No model was trained.
- **Before InteractIQ is sold, ask a lawyer** whether this kind of testing is covered, or replace these recordings with your own.
- `tables` shows children. MIT published it. No names were noted, and the clips are deleted after this evaluation.
- Older test recording A was fetched from YouTube with a download tool on 10 December, before this work ([DATASET_PROVENANCE.md](DATASET_PROVENANCE.md)). Replace it with MIT's own file.

### Not used

| Source | Reason |
|---|---|
| TESS-India classroom videos | The site refused automatic downloads (403). I did not work around it. A person can download them in a browser |
| TIMSS classroom videos | Need a personal account and local storage only |
| Automatic YouTube captions | Not reliable enough to measure against |

## How it was measured

| Kind of evidence | Used for |
|---|---|
| Human-verified ground truth | **None exists** |
| Official transcripts that name the speakers | Words, teacher or student, and questions in 11 classes. They look edited by people, but MIT does not say so |
| Official transcript that marks replies only | `nptel`, "English-Verified" by NPTEL |
| Automatic captions | Not used |
| My own look or listen | Hand raises, samples of errors |
| Synthetic | Teacher microphone, see below |

Each word of the transcript is matched to a word of the report, and the speakers are compared there. Caption times are not used, because they count pauses as speech. The tool is `classroom-analytics score-transcript`.

**Which classes were used for what.** Settings were chosen on `digid`, `tables`, `poverty`, `roughcuts`, `nptel`, and three older MIT recordings. `payments`, `ling`, `deep`, and `studies` were then tried once. The new version marked a student as the teacher in `payments`, so the choice of the teacher was improved and all classes were run again. For that choice `payments` is therefore no longer independent. `fresh1` to `fresh3` were chosen last and run once, with nothing changed afterwards except how the waiting time is measured.

## Results

"Word errors" also count fillers, repeats, and side talk that the official transcripts leave out, so the real error is lower.

| Class | Word errors | Teacher's words credited to the teacher | Students' words found | Called student and right | Questions: right / found |
|---|---|---|---|---|---|
| `fresh1` | 15.6% | 99.0% | 86.3% of 372 | 71% | 65% / 92% of 12 |
| `fresh2` | 10.0% | 99.9% | 93.3% of 30 | 78% | 100% / 100% of 5 |
| `fresh3` | 7.2% | 100% | 0 of 4 | – | 83% / 100% of 5 |
| `payments` | 13.3% | 98.2% | 97.8% of 1,368 | 93% | 69% / 42% of 26 |
| `ling` | 15.7% | 99.0% | 83.0% of 289 | 83% | 93% / 64% of 22 |
| `deep` | 11.5% | 99.4% | 98.0% of 541 | 91% | 57% / 61% of 18 |
| `studies` | 28.8% | 95.4% | 95.9% of 1,164 | 87% | 62% / 54% of 13 |
| `digid` | 15.8% | 97.0% | 96.4% of 944 | 89% | 61% / 78% of 18 |
| `tables` | 20.8% | 91.4% | 91.2% of 1,022 | 84% | 75% / 76% of 62 |
| `poverty` | 18.7% | 99.9% | 75.0% of 20 | 100% | 86% / 100% of 6 |
| `roughcuts` | 19.2% | 91.5% | 93.3% of 758 | 82% | 75% / 73% of 15 |

In `fresh1` a guest expert speaks 50 words. InteractIQ knows only one teacher and calls everybody else a student, which explains part of the 71%.

In `nptel`, student speech was found at 8 of the 9 marked replies in this part. Another 18 seconds were called student speech away from any mark.

### Before and after, on classes that no setting was chosen on

| | Released before | New |
|---|---|---|
| `fresh1` to `fresh3`: word errors, average | 11.7% | 10.9% |
| Students' words found | 82.3% of 406 | 86.0% |
| Called student and right, `fresh1` | 81% | 71% (worse, partly the guest) |
| Questions found, `fresh1` / `2` / `3` | 50% / 40% / 60% | 92% / 100% / 100% |
| `payments`, `ling`, `deep`, `studies`: word errors, average | 17.6% | 17.3% |
| Students' words found | 70.7% of 3,362 | 95.9% |

### Length of the student's turn

| Student says | Turns | Heard | Credited to a student |
|---|---|---|---|
| 1 to 3 words | 63 | 79% | **52%** |
| 4 to 10 words | 77 | 90% | 82% |
| More than 10 words | 123 | 100% | 99% |

Short replies are the main weakness. A quick "yes" often ends up with the teacher or is not heard.

### What the reports showed

| Class | Teacher talk | Student talk | Student share of words: transcript / report | Student voices | Questions: teacher / student | No reply detected | Average wait | Teacher choice |
|---|---|---|---|---|---|---|---|---|
| `fresh1` | 66% | 25% | 27% / 30% | 10 | 11 / 6 | 4 | 0.5 s | sure |
| `fresh2` | 90% | 2% | 2% / 2% | 1 | 3 / 3 | 3 | – | sure |
| `fresh3` | 87% | 0% | 0% / 0% | 0 | 6 / 0 | 6 | – | sure |
| `payments` | 23% | 74% | 78% / 77% | 6 | 7 / 9 | 0 | 0.5 s | unsure |
| `ling` | 68% | 18% | 18% / 18% | 9 | 14 / 1 | 7 | 0.5 s | sure |
| `deep` | 64% | 31% | 30% / 30% | 10 | 9 / 14 | 5 | 1.1 s | sure |
| `studies` | 27% | 73% | 72% / 71% | 9 | 8 / 5 | 0 | 0.8 s | unsure |
| `digid` | 41% | 53% | 61% / 62% | 10 | 17 / 6 | 6 | 0.3 s | sure |
| `tables` | 35% | 65% | 59% / 60% | 6 | 30 / 33 | 3 | 0.5 s | unsure |
| `poverty` | 87% | 1% | 2% / 1% | 1 | 7 / 0 | 4 | 3.1 s | sure |
| `roughcuts` | 31% | 51% | 57% / 58% | 4 | 7 / 9 | 0 | 0.8 s | unsure |
| `nptel` | 70% | 8% | – | 4 | 29 / 1 | 18 | 1.4 s | sure |

The students' share of words is within about 3 points of the transcript in every class. In four of the five classes where students speak more than the teacher, the report says that its choice of the teacher is unsure. The choice was right in all five.

The number of student voices cannot be checked, because the transcripts call most students "AUDIENCE". Treat it as "at least".

## Problems found, and what was done

| Problem | Seen in | Now |
|---|---|---|
| The most talkative child was called the teacher | `tables` | The choice also uses who takes part in most exchanges and who asks. Fixed there, but marked unsure |
| Several students were merged into one voice, or into the teacher | all discussions | Mixed voice groups are taken apart. Students' words found rose from 31% to 93% in `roughcuts` |
| Words were lost where two pieces of sound were joined, and a whole student reply was skipped | older recordings, `poverty` | Longer pieces, joined in the middle. Skipped speech is heard again |
| "Right?" and "okay?" were counted as questions | several lectures | Listed, but not counted |
| The waiting time was 0.0 s in every lively class | `digid`, `tables`, `payments`, `studies` | Measured between words instead of 1.5 s windows |
| A teacher's own microphone was usually ignored | simulation | See below |

## Teacher microphone, simulated

No public class comes with a separate teacher microphone. For eight of the classes I built one from the recording: students 20 dB quieter, another sound colour, noise, and a short delay.

| Condition | Released rule: teacher found | New rule |
|---|---|---|
| Normal volume | 3 of 8 | 8 of 8 |
| Very quiet microphone | 2 of 8 | 7 of 8 |
| Students only 8 dB quieter | 1 of 8 | 7 of 8 |
| Microphone started 1 s late | not tried | 8 of 8 |
| Online class, students silent in the microphone | not tried | 8 of 8 |
| Automatic volume control | not tried | 0 of 8, says "uncertain" |
| Microphone file of another class, or muted | not tried | "uncertain" in all 16, as it should be |

No case led to a wrong teacher. This is a simulation. Try it with a real microphone before you rely on it.

## Speed

| | |
|---|---|
| 10 minutes of class | 109 to 127 s, that is 0.18 to 0.21 of its length |
| Released version, same server | 254 to 264 s, 0.42 to 0.43 |
| Most memory used by the analysis | 2.2 GB |
| On a laptop without matrix units (Intel, AVX2) | about 3 times the length of the class. Use the server |

## What could not be tested

- A real school classroom, a fixed microphone in the room, or a class in another language.
- Recording in the browser by a teacher.
- Whether two students were told apart correctly.
- Overlapping speech. The transcripts write one speaker at a time.

## Conclusion

The report's main numbers, teacher and student talk, are good on public recordings with clear sound. Use them in a pilot. Treat questions, waiting time, and short replies as estimates, and check five minutes of each new classroom by ear with the [annotation guide](HUMAN_ANNOTATION_GUIDE.md) before you quote any percentage.
