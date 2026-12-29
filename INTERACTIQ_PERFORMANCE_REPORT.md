# InteractIQ performance report

Video analysis was not included in the audio benchmark. It remains disabled by default.

## Original production-style run

Session `b4181df6e5d6471098730ee87be80369` on the EC2 CPU host:

| Stage | Seconds |
| --- | --- |
| VAD | 2.04 |
| ASR Nano | 34.91 |
| Speech recovery | 0.03 |
| P1 total | 36.99 |
| ECAPA embedding | 23.75 |
| Clustering | 0.21 |
| Timeline | 0.01 |
| P2 total | 23.98 |
| Full pipeline wall | 64.23 |
| Recording | 373.26 |
| RTF | 0.172 |

ASR and ECAPA dominate. Clustering and timeline construction are negligible beside them.

## Local replay after the latest accuracy changes

The local replay reused the stored VAD and Nano transcript, then ran P2–P4 with the teacher microphone.

| Stage | Seconds |
| --- | --- |
| Windows | 0.01 |
| ECAPA | 38.77 |
| Clustering | 0.26 |
| Timeline | 0.01 |
| P2 total | 39.04 |
| P2–P4 replay wall | 39.97 |
| P4 | 0.14 |

A second local P2 pass, after the model was already loaded, took 34.89 s wall time. Peak process RSS during that pass was 1966.2 MB. That memory figure includes the loaded ECAPA model and the 373 s waveforms. It is a local measurement, not the EC2 host measurement.

This laptop’s ECAPA stage was slower than the original EC2 embedding stage. The replay wall time is not a full-pipeline RTF, because ASR was not rerun.

A full local Nano analysis was attempted earlier. Model preload took 17.1 s. ASR then remained inside Cohere encoder generation and did not finish in a practical local window, so that run was stopped. No new full-pipeline RTF is claimed for this laptop.

## What was and was not optimized

Kept:

- Silero VAD
- Cohere Nano word timestamps
- ECAPA embeddings for speech windows that pass the voiced-duration gate
- Automatic clustering
- Teacher-microphone check when a mic WAV exists

Changed without dropping an analysis stage:

- Low-voiced windows are no longer embedded. On this recording that saved no embeddings, because all 438 kept windows passed the 0.30 s voiced gate.
- Overlap resolution, question attribution, lesson labels, and report generation remain report-time or timeline work. P4 stayed about 0.14 s.

Not done:

- No reduction of the 1.5 s / 0.75 s embedding window and hop
- No removal of ASR, VAD, or clustering
- No GPU path
- No video work inside the audio benchmark
- No new EC2 full-pipeline timing

The original EC2 result, 373.3 s processed in 64.2 s, remains the reference full-pipeline measurement until the updated pipeline is run again on that host. This work did not deploy that rerun.
