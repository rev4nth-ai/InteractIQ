import recA from "./yt_rec_a_eval.json";
import recB from "./yt_rec_b_eval.json";
import recC from "./yt_rec_c_eval.json";

export interface V1Eval {
  recording_id: string;
  labelled_start_s: number;
  labelled_end_s: number;
  der: number;
  speaker_count_pred: number;
  speaker_count_gt: number;
  teacher_talk_pred_s: number;
  teacher_talk_gt_s: number;
  teacher_talk_abs_error_s: number;
  questions_teacher: { precision: number; recall: number; f1: number };
  questions_student: { precision: number; recall: number; f1: number };
  speaker_count_method: string;
  teacher_rule: string;
}

export interface V1Recording {
  id: string;
  label: string;
  eval: V1Eval;
  studentTalkS: number;
  note: string;
}

export const V1_RECORDINGS: V1Recording[] = [
  {
    id: "yt_rec_a",
    label: "Recording A",
    eval: recA,
    studentTalkS: 0,
    note: "Single-speaker configuration was preserved. Teacher question precision stayed 1.0.",
  },
  {
    id: "yt_rec_b",
    label: "Recording B",
    eval: recB,
    studentTalkS: 24.4,
    note: "Predicted student talk totalled 24.4 s, but only about 5 s of it overlapped the labelled student turns. Students in this room are about 25 dB quieter than the teacher.",
  },
  {
    id: "yt_rec_c",
    label: "Recording C",
    eval: recC,
    studentTalkS: 21.8,
    note: "Predicted speaker count matched the labelled count of 2. About 21 of 77 labelled student seconds were found, with few false detections.",
  },
];

export const V1_CHARTS = [
  { src: "/showcase/phase11_der.png", alt: "V1 DER-like scores for recordings A, B, and C" },
  { src: "/showcase/phase11_teacher_talk_error.png", alt: "V1 teacher talk-time error for recordings A, B, and C" },
  { src: "/showcase/phase11_question_f1.png", alt: "V1 question F1 for recordings A, B, and C" },
  { src: "/showcase/phase11_speaker_counts.png", alt: "V1 predicted versus labelled speaker counts" },
  { src: "/showcase/phase10_vs_phase11.png", alt: "Earlier baseline compared with the v1 final evaluation" },
];

export const FEATURED_SESSION_IDS = [
  "99ae3cc5bc1e4546b2efbd9fd8308065",
  "dce6f7bbd34947108330fc13ca450613",
  "3011a1d454a247f9853594574040dd7b",
];
