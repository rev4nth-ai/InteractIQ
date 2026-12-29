# Video validation report

Date: 2026-12-22
Host: EC2 `i-0ec087bd1b302eb78`

Video analysis remains optional. Audio-only analysis continues independently. Face detection is not identity recognition and is not proof of speaking.

## Environment

| Check | Result |
|---|---|
| OpenCV installed on EC2 | yes, `opencv-python-headless` 5.1.0 |
| Haar cascade / `CascadeClassifier` | not available in this OpenCV 5 build |
| MediaPipe | 1.5.0 installed during validation; `solutions.face_detection` is absent, so MediaPipe was not used |
| YuNet ONNX | deployed at `pipeline/models/face_detection_yunet_2023mar.onnx` |
| GPU packages | not installed |
| Production flag | `INTERACTIQ_ENABLE_VIDEO=0` |

Existing classroom uploads on EC2 are audio-only WebM files. OpenCV could not open any of the 15 stored upload files as video (`opened_video_files 0`).

## CPU validation run

A 4.0 s, 10 fps, 512×512 sample video was generated from a public OpenCV sample still and processed with YuNet at 1 sampled frame per second.

| Metric | Value |
|---|---|
| Status | completed |
| Detector | `opencv_yunet` |
| Sampled frames | 4 |
| Face detections | 4 |
| Anonymous tracks | 1 (`VIS_01`, identity_verified=false) |
| Processing time | 0.054 s |
| Wall time | 0.055 s |
| Peak RSS delta | 44540 KB |
| Speaking proven | false |
| Timestamp association | attempted, temporal overlap only |
| Audio/video duration sync | aligned, delta 0.0 s |

A first synthetic clip with no detectable face completed with 0 detections. That run is not treated as a face-detection success.

## What was implemented

- Configurable sampling via `INTERACTIQ_VIDEO_SAMPLE_FPS` (default 1)
- Timestamp preservation on sampled frames
- OpenCV YuNet face detection on CPU
- Anonymous visible-person tracking by bounding-box proximity
- Video metadata fields for detector, sample rate, processing time, tracks, and sync
- Temporal association with speech turns, labelled as overlap only
- Skip/missing/unreadable paths that leave audio analysis unchanged

## What was not claimed

- No facial recognition
- No speaker-to-face identity
- No claim that a visible person is the active speaker
- No classroom video recording was available on EC2 for a live multi-person video session

## Recommendation

Keep `INTERACTIQ_ENABLE_VIDEO=0` until classroom uploads actually contain a video stream. The detector is installed and measured, but enabling it on the current audio-only recordings would only produce `unreadable` or `missing_video` results.
