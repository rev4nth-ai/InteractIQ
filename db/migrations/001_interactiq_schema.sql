-- InteractIQ Supabase schema. Apply in the Supabase SQL editor.
-- Do not run destructive resets against an existing production database.
-- Media binaries stay in private Storage buckets, not in PostgreSQL.

create extension if not exists pgcrypto;

create table if not exists classrooms (
  classroom_id text primary key,
  name text not null default 'Untitled classroom',
  subject text,
  teacher_name text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists classroom_sessions (
  session_id text primary key,
  classroom_id text references classrooms(classroom_id),
  title text not null default 'Untitled class',
  status text not null default 'created',
  source_type text,
  consent_recording boolean not null default false,
  duration_s double precision,
  speaker_count integer,
  lesson_json text,
  metrics_json text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists classroom_sessions_status_idx on classroom_sessions(status);
create index if not exists classroom_sessions_classroom_idx on classroom_sessions(classroom_id);

create table if not exists recording_metadata (
  session_id text primary key references classroom_sessions(session_id) on delete cascade,
  original_filename text,
  audio_format text,
  sample_rate_hz integer,
  channels integer,
  duration_s double precision,
  storage_backend text not null default 'local_private',
  audio_object_key text,
  video_object_key text,
  updated_at timestamptz not null default now()
);

create table if not exists speaker_profiles (
  id bigserial primary key,
  session_id text not null references classroom_sessions(session_id) on delete cascade,
  speaker_id text not null,
  anonymous_label text,
  role text,
  talk_s double precision,
  turn_count integer,
  uncertain boolean not null default false,
  verified_identity boolean not null default false
);
create index if not exists speaker_profiles_session_idx on speaker_profiles(session_id);

create table if not exists speaker_embeddings (
  id bigserial primary key,
  session_id text not null references classroom_sessions(session_id) on delete cascade,
  speaker_id text not null,
  embedding_ref text,
  dims integer
);
create index if not exists speaker_embeddings_session_idx on speaker_embeddings(session_id);

create table if not exists transcript_segments (
  id bigserial primary key,
  session_id text not null references classroom_sessions(session_id) on delete cascade,
  start_s double precision not null default 0,
  end_s double precision not null default 0,
  speaker_id text,
  role text,
  text text
);
create index if not exists transcript_segments_session_idx on transcript_segments(session_id);

create table if not exists speaker_attributions (
  id bigserial primary key,
  session_id text not null references classroom_sessions(session_id) on delete cascade,
  start_s double precision not null default 0,
  end_s double precision not null default 0,
  speaker_id text,
  overlap_json text,
  uncertain boolean not null default false
);
create index if not exists speaker_attributions_session_idx on speaker_attributions(session_id);

create table if not exists detected_questions (
  id bigserial primary key,
  session_id text not null references classroom_sessions(session_id) on delete cascade,
  question_id text,
  start_s double precision,
  end_s double precision,
  asker_speaker_id text,
  asker_role text,
  text text
);
create index if not exists detected_questions_session_idx on detected_questions(session_id);

create table if not exists talk_time_metrics (
  session_id text primary key references classroom_sessions(session_id) on delete cascade,
  teacher_talk_s double precision,
  student_talk_s double precision,
  silence_s double precision,
  teacher_talk_pct double precision,
  student_talk_pct double precision,
  questions_teacher integer,
  questions_student integer,
  metrics_json text
);

create table if not exists learning_effectiveness_metrics (
  session_id text primary key references classroom_sessions(session_id) on delete cascade,
  lesson_relevance_pct double precision,
  on_topic_s double precision,
  off_topic_s double precision,
  concept_coverage_pct double precision,
  payload_json text
);

create table if not exists video_analysis (
  session_id text primary key references classroom_sessions(session_id) on delete cascade,
  status text,
  visible_person_tracks integer,
  payload_json text
);

create table if not exists processing_jobs (
  session_id text primary key references classroom_sessions(session_id) on delete cascade,
  status text not null default 'created',
  stage text,
  error text,
  updated_at timestamptz not null default now()
);

create table if not exists generated_reports (
  session_id text primary key references classroom_sessions(session_id) on delete cascade,
  json_ref text,
  markdown_ref text,
  pdf_ref text,
  updated_at timestamptz not null default now()
);

create table if not exists speaker_corrections (
  id bigserial primary key,
  session_id text not null references classroom_sessions(session_id) on delete cascade,
  payload_json text not null,
  created_at timestamptz not null default now()
);
create index if not exists speaker_corrections_session_idx on speaker_corrections(session_id);

alter table classrooms enable row level security;
alter table classroom_sessions enable row level security;
alter table recording_metadata enable row level security;
alter table speaker_profiles enable row level security;
alter table speaker_embeddings enable row level security;
alter table transcript_segments enable row level security;
alter table speaker_attributions enable row level security;
alter table detected_questions enable row level security;
alter table talk_time_metrics enable row level security;
alter table learning_effectiveness_metrics enable row level security;
alter table video_analysis enable row level security;
alter table processing_jobs enable row level security;
alter table generated_reports enable row level security;
alter table speaker_corrections enable row level security;

-- The FastAPI backend uses the database URL / service role and is the only writer.
-- Anonymous and authenticated browser clients have no direct table access.
