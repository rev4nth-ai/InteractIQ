# Video evaluation

Written for engineers, and for whoever decides if a school may use video. Measured on 29 December 2026.

## Short answer

Hand-raise detection works on clear pictures and on two of three public classroom videos that show raised hands or none. It has **not** been tested with a fixed camera in a normal school classroom. Video stays off by default and is not needed for any other part of the report.

## What it does

| Output | How | What it does not mean |
|---|---|---|
| People in view: typical and most | Body points in one picture per second | Not attendance. Hidden people and people outside the picture are missed |
| Possible hand raises, with time | The wrist is above the eyes and the forearm points up, for about a second, or the arm is stretched far up | Not confirmed raises. Stretching or writing high on a board can count |
| Raise near a question | It starts during a teacher question or up to 10 s after it | Not that this student answered |
| Anonymous tracks | A person is followed from picture to picture | Not a person count. A camera cut or move starts new tracks |
| Movement per minute | Change of the whole picture | Not attention or behaviour |
| Sound and picture in step | Compares the time stamps and lengths in the file | |

Nothing recognises faces, and nothing is said about attention, feelings, ability, or understanding.

## Consent and privacy

- An administrator must switch video on for the server, **and** the teacher must choose it for each class. Both are off by default.
- The footage is deleted after counting. In the test runs, no video file was left on the server.
- Only times and counts are kept. No pictures, names, or body points are stored.

## Choice of method

The old module counted faces with OpenCV or, where it was installed, MediaPipe. Faces say nothing about arms, so hand raises need body points. I tried OpenMMLab's RTMO-s, which finds the body points of everybody in one pass.

- Licence: Apache 2.0. The model file is 38 MB and its checksum is verified.
- It runs with ONNX Runtime on the CPU. OpenCV can load it too, but crashes when the number of people changes between pictures.
- If the model is not installed, the report says so and shows people in view from face detection instead.

## Test 1: photos with known body points

431 photos of the COCO 2017 validation set, whose body points were marked by people. All 171 photos with a raised hand and 260 random others were used. Whether a hand is raised was decided by the same rule on the human points, so this tests the detector, not the definition.

| | Result |
|---|---|
| People with a raised hand | 187 |
| Found | 164 (88%) |
| Wrongly flagged | 2 of 615 other people (precision 99%) |
| Large people in the photo | 104 of 112 found |
| Medium | 55 of 69 found |
| Small | 5 of 6 found |

These are everyday and sports photos, not classrooms.

## Test 2: public classroom videos

Three 10-minute parts of MIT OpenCourseWare classes, through the complete server path. Sources and licences are in [YOUTUBE_CLASSROOM_EVALUATION.md](YOUTUBE_CLASSROOM_EVALUATION.md).

| Class | People in view, typical / most | Raises reported | Checked by eye |
|---|---|---|---|
| `tables`: group work with children, moving camera | 5 / 13 | 7 | All 7 are raised arms. One raise was counted twice because the camera moved. No held raise was missed in 120 pictures I looked at |
| `roughcuts`: adults discussing films | 3 / 6 | 1 | Correct |
| `studies`: seminar | 5 / 12 | 0 | Pictures of the first 4 minutes were checked. No raise was missed |

I checked these myself, once. Nobody else has.

The first version reported gestures such as a hand in the hair or both hands on the head. The rule now needs a clearly lifted wrist or about a second of holding, and these are gone.

Camera work limits this test. These videos were filmed by people who follow the speaker, so many students are outside the picture. A fixed camera at the front would see more students, but smaller.

## Speed and memory on the server

| | |
|---|---|
| One picture | 0.21 to 0.23 s |
| 10 minutes of class, one picture per second | 126 to 136 s |
| Together with the sound analysis | 245 to 274 s for 10 minutes |
| Memory of the video process | 0.24 GB |

So video roughly doubles the computing time.

## Known limits

- A hand that is raised and lowered within a second is often missed.
- Students far from the camera, or behind others, are missed.
- Several hands at the same time are counted separately only while the camera stands still.
- Dark pictures are counted and reported, but not corrected.
- Not tested: a fixed classroom camera, school uniforms, wheelchairs, face coverings, or low light.

## Before a school uses it

1. Get written consent for video, separately from sound.
2. Record one class with a fixed camera at the front, as high as possible.
3. Count the raised hands by eye for 10 minutes and compare them with the report.
4. Switch video on for that school only if the comparison is good enough for its purpose.

Installation: [DEPLOYMENT.md](DEPLOYMENT.md).

## How to repeat the tests

```bash
python -m classroom_analytics.pipeline.hand_raise          # install the model
python -m pytest tests/test_video.py                       # drawn figures and generated clips
echo '{"path": "class.mp4"}' | INTERACTIQ_VIDEO_SAMPLE_FPS=1 python -m classroom_analytics.pipeline.video_intel
```
