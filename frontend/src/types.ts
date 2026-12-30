export type SessionStatus =
  | "created"
  | "uploaded"
  | "processing"
  | "completed"
  | "failed";

export type PipelineStage =
  | "ready"
  | "uploading"
  | "preparing_audio"
  | "detecting_speech"
  | "transcribing"
  | "identifying_speakers"
  | "classifying_roles"
  | "detecting_questions"
  | "calculating_analytics"
  | "generating_report"
  | "report_ready"
  | "failed";

export interface Session {
  session_id: string;
  title: string;
  status: SessionStatus;
  stage: PipelineStage | string;
  completed_stages: string[];
  created_at: string;
  updated_at: string;
  duration_s: number | null;
  processing_started_at: string | null;
  processing_finished_at: string | null;
  elapsed_processing_s?: number | null;
  error: string | null;
  audio_ready: boolean;
  analysis_started: boolean;
  asr_model: string | null;
  device: string;
  roles_verified: boolean;
  mic_reference_bytes?: number | null;
  audio_diagnostics?: {
    duration_s?: number;
    peak?: number;
    rms?: number;
    clip_fraction?: number;
    clipping_warning?: boolean;
  } | null;
  /** Only with a report, because it can be long. */
  syllabus_text?: string | null;
  source_type?: string | null;
  source_platform?: string | null;
  source_url?: string | null;
  original_filename?: string | null;
  audio_format?: string | null;
  sample_rate_hz?: number | null;
  channels?: number | null;
  processing_duration_s?: number | null;
  diarization_method?: string | null;
  consent_recording?: boolean;
  classroom_id?: string | null;
  subject?: string | null;
  lesson_title?: string | null;
  topic?: string | null;
  learning_objectives?: string[];
  key_concepts?: string[];
  reanalysis_of?: string | null;
  /** False for people who may read the class but not change it. */
  can_edit?: boolean;
}

export interface Speaker {
  speaker_id: string;
  role: "teacher" | "student" | string;
  total_speech_s: number;
}

export interface TimelineTurn {
  start_s: number;
  end_s: number;
  speaker_id: string | null;
  role: "teacher" | "student" | "silence" | string;
  /** How often turns like this one had the right role in tests on public classes. */
  confidence?: number;
  certainty?: "clear" | "likely" | "weak";
}

export interface Word {
  text: string;
  start_s: number;
  end_s: number;
  language: string;
  speaker_id: string;
  role: string;
  boundary?: boolean;
  assignment_rule?: string;
  overlap_speakers?: string[];
}

export interface Question {
  id: string;
  question_type?: string;
  /** What it asks for, judged by its wording. Missing for check-ins such as "…, right?". */
  kind?: "recall" | "understanding" | "application" | "other";
  /** What it is for, for example teacher_knowledge_check. Judged by its wording or chosen by a person. */
  purpose?: string;
  review?: "confirmed" | "rejected" | "added";
  confidence?: number | null;
  text: string;
  start_s: number;
  end_s: number;
  asker_speaker_id: string;
  asker_role: "teacher" | "student" | string;
  method: string;
}

export interface Metrics {
  teacher_talk_pct: number;
  student_talk_pct: number;
  silence_pct: number;
  teacher_talk_s?: number;
  student_talk_s?: number;
  silence_s?: number;
  num_distinct_students: number;
  questions_teacher: number;
  questions_student: number;
  longest_uninterrupted_teacher_s: number;
  wait_time_avg_s: number | null;
  teacher_questions_unanswered?: number;
  avg_wait_time_s?: number | null;
  num_students?: number;
  uncertain_s?: number;
}

export interface AnalyticsResult {
  schema_version: string;
  meta: {
    recording_id: string;
    duration_s: number;
    sample_rate_hz: number;
    device: string;
    created_at_iso?: string;
    models?: Record<string, string>;
    methods?: {
      speaker_count?: string;
      clustering?: string;
      teacher_rule?: string;
      teacher_confidence?: number | null;
      teacher_uncertain?: boolean | null;
      speaker_count_uncertain?: boolean;
      question_method?: string;
    };
    pipeline_wall_s?: number;
    pipeline_realtime_factor?: number;
  };
  speakers: Speaker[];
  metrics: Metrics;
  timeline: TimelineTurn[];
  words: Word[];
  questions: Question[];
  speaker_intelligence?: {
    speaker_count_predicted: number;
    forced_speaker_count: boolean;
    profiles: Array<{
      speaker_id: string;
      anonymous_label?: string;
      role?: string;
      talk_s: number;
      turn_count: number;
      uncertain: boolean;
      /** Why this voice should be checked by ear. Empty when nothing stood out. */
      doubts?: string[];
    }>;
    overlap_turns: Array<{ start_s: number; end_s: number; speaker_id?: string | null }>;
    notes: string[];
  };
  lesson_analytics?: {
    has_lesson_context: boolean;
    method?: string;
    /** Every score is null when no plan was given. Null is not zero. */
    lesson_relevance_pct: number | null;
    on_topic_s: number | null;
    related_s: number | null;
    off_topic_s: number | null;
    unclear_s: number | null;
    shares_pct?: Record<"on_topic" | "related" | "off_topic" | "unclear", number | null>;
    judged_speech_s?: number;
    definitions?: Record<string, string>;
    level_text?: Record<string, string>;
    frequent_terms?: Array<{ term: string; times: number }>;
    concept_evidence?: Array<{
      concept: string;
      levels: Record<string, boolean>;
      turns: number;
      speech_s: number;
      question_count: number;
      similar_at_s?: number[];
      quotes: Array<{ start_s: number; role: string; text: string }>;
    }>;
    concept_coverage_pct: number | null;
    practical_example_count: number;
    teacher_content_coverage_s: number | null;
    student_academic_participation_s: number | null;
    disclaimer: string;
    topic_breakdown?: Array<{ label: string; duration_s: number }>;
    segments?: Array<{
      start_s: number;
      end_s: number;
      label: string;
      text: string;
      evidence: string;
      confidence?: number;
    }>;
    objective_coverage?: Array<{ objective: string; mentioned: boolean; evidence?: Array<{ start_s: number; role: string | null; text: string; why: string }> }>;
    covered_concepts?: string[];
    missing_concepts?: string[];
  };
  video_analytics?: {
    enabled: boolean;
    status: string;
    reason?: string;
    visible_people?: { typical: number; most: number; note: string } | null;
    hand_raises?: {
      status: string;
      reason?: string;
      event_count?: number;
      near_a_question?: number;
      most_at_once?: number;
      note?: string;
      events?: Array<{ start_s: number; end_s: number; question_id: string | null }>;
    };
    disclaimer?: string;
  };
  accounting?: {
    recording_s: number;
    accounted_s: number;
    parts_s: Record<string, number>;
    parts_pct: Record<string, number>;
    consistent: boolean;
    disagreements: Array<{ name: string; shown_s: number; timeline_s: number }>;
  };
  participation?: {
    disclaimer: string;
    speakers: Array<{
      speaker_id: string;
      role?: string;
      talk_s: number;
      turn_count: number;
      average_turn_s: number;
      short_responses: number;
      long_responses: number;
      participation_share: number;
      longest_turn_s?: number;
      shortest_turn_s?: number;
      talk_pct_of_recording?: number | null;
      questions_asked?: number;
      replies_to_teacher?: number;
      patterns?: string[];
    }>;
    pattern_text?: Record<string, string>;
    outcome_text?: Record<string, string>;
    /** Seconds each voice spoke in equal parts of the class. */
    activity?: { part_s: number; voices: Record<string, number[]> };
    exchanges?: { teacher_to_student: number; student_to_teacher: number; student_to_student: number; pairs: Array<{ from: string; to: string; count: number }> };
    question_outcomes?: Record<string, number>;
    reply_window_s?: number;
    teacher_questions?: number;
    student_responses_to_teacher_questions: Array<{
      question_id?: string;
      response_speaker_id?: string | null;
      response_speaker_ids?: string[];
      gap_s?: number;
      outcome?: string;
      certainty?: "clear" | "likely" | "weak" | "confirmed" | null;
    }>;
    unanswered_teacher_questions: Array<{ question_id?: string; text?: string; start_s?: number; outcome?: string }>;
    questions_followed_by_another?: Array<{ question_id?: string }>;
    possible_interruptions: Array<{ start_s?: number; from_speaker_id?: string; to_speaker_id?: string }>;
    uncertain_word_count: number;
    uncertain_s?: number;
    duration_reconciliation?: {
      recording_s: number;
      accounted_s: number;
      delta_s: number;
      tolerance_s: number;
      within_tolerance: boolean;
    };
  };
  human_verification?: { status: string; ground_truth_present?: boolean; original_predictions_preserved?: boolean };
  evaluation?: {
    available: boolean;
    reason?: string;
    warnings?: string[];
    diarization?: { der?: number; speaker_attribution_accuracy?: number | null; speaker_count_pred?: number; speaker_count_gt?: number };
    roles?: Record<"teacher" | "student", { found: number | null; correct_when_named: number | null; short_turns: { count: number; heard: number; right_role: number } }>;
    transcription?: { wer: number | null } | null;
    talk_time?: { teacher_abs_error_s?: number; student_abs_error_s?: number };
    questions?: { available: boolean; reason?: string; teacher?: { precision: number; recall: number }; student?: { precision: number; recall: number } };
  };
  speaker_review?: {
    mixed_audio_preserves_identities: boolean;
    speaker_count_predicted: number;
    separation_uncertain: boolean;
    role_uncertain: boolean;
    teacher_reference: string;
    teacher_match_speaker_id: string | null;
    teacher_match_similarity: number | null;
    teacher_match_closer_by_db?: number | null;
    manual_corrections_applied?: boolean;
    notes: string[];
  };
}

export interface GroundTruthDoc {
  recording_id: string;
  duration_s: number;
  annotation_version?: string;
  annotator?: string;
  review_status: string;
  started_from?: "prediction" | "blank";
  scope_start_s?: number;
  scope_end_s?: number;
  transcripts_reviewed?: boolean;
  questions_reviewed?: boolean;
  speakers?: Array<{ speaker_id?: string; role?: string }>;
  turns: Array<{
    start_s: number;
    end_s: number;
    speaker_id: string;
    overlap?: boolean;
    unknown?: boolean;
    transcript?: string;
    unintelligible?: boolean;
    question?: boolean;
    review_status?: string;
  }>;
  words?: Array<{ text: string; start_s?: number; end_s?: number }>;
  questions?: Array<{ start_s: number; end_s: number; speaker_id?: string; text: string; question_status: string }>;
  lesson_segments?: Array<Record<string, unknown>>;
}

export interface ReportPayload {
  session: Session;
  result: AnalyticsResult;
  disclaimer: string;
}

export const STAGE_LABELS: Record<string, string> = {
  uploading: "Uploading recording",
  preparing_audio: "Preparing audio",
  detecting_speech: "Detecting speech",
  transcribing: "Transcribing speech",
  identifying_speakers: "Identifying speakers",
  classifying_roles: "Classifying teacher and student turns",
  detecting_questions: "Detecting questions",
  calculating_analytics: "Calculating analytics",
  generating_report: "Generating report",
};

export const STAGE_ORDER = [
  "uploading",
  "preparing_audio",
  "detecting_speech",
  "transcribing",
  "identifying_speakers",
  "classifying_roles",
  "detecting_questions",
  "calculating_analytics",
  "generating_report",
] as const;
