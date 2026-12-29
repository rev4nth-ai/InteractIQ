-- Schools, students, assessments, teaching materials, and generated insights.
-- Additive only and safe to re-run. No existing table is altered.
-- Apply BEFORE starting an API version that uses these tables, so they never
-- exist without row level security.

create table if not exists schools (
  school_id text primary key,
  name text not null,
  created_by uuid,
  created_at timestamptz not null default now()
);

create table if not exists school_members (
  school_id text not null references schools(school_id) on delete cascade,
  user_id uuid not null,
  role text not null default 'coordinator' check (role in ('school_admin', 'coordinator')),
  created_at timestamptz not null default now(),
  primary key (school_id, user_id)
);
create index if not exists school_members_user_idx on school_members(user_id);

create table if not exists school_classrooms (
  classroom_id text primary key references classrooms(classroom_id) on delete cascade,
  school_id text not null references schools(school_id) on delete cascade
);
create index if not exists school_classrooms_school_idx on school_classrooms(school_id);

-- Names are entered by the teacher. They are never linked to a speaker cluster.
create table if not exists students (
  student_id text primary key,
  classroom_id text not null references classrooms(classroom_id) on delete cascade,
  display_name text not null,
  external_ref text,
  created_at timestamptz not null default now()
);
create index if not exists students_classroom_idx on students(classroom_id);

create table if not exists assessments (
  assessment_id text primary key,
  classroom_id text not null references classrooms(classroom_id) on delete cascade,
  title text not null,
  kind text not null default 'quiz' check (kind in ('quiz', 'exam', 'marksheet')),
  held_on date not null,
  created_by uuid,
  created_at timestamptz not null default now()
);
create index if not exists assessments_classroom_idx on assessments(classroom_id);

create table if not exists assessment_items (
  item_id text primary key,
  assessment_id text not null references assessments(assessment_id) on delete cascade,
  position integer not null default 0,
  topic text not null,
  prompt text,
  max_marks double precision not null check (max_marks > 0)
);
create index if not exists assessment_items_assessment_idx on assessment_items(assessment_id);

-- A missing row means the student was not marked. It is never treated as zero.
create table if not exists assessment_scores (
  item_id text not null references assessment_items(item_id) on delete cascade,
  student_id text not null references students(student_id) on delete cascade,
  marks double precision not null check (marks >= 0),
  answer text,
  primary key (item_id, student_id)
);
create index if not exists assessment_scores_student_idx on assessment_scores(student_id);

create table if not exists materials (
  material_id text primary key,
  classroom_id text not null references classrooms(classroom_id) on delete cascade,
  title text not null,
  filename text,
  kind text not null,
  char_count integer not null default 0,
  chunk_count integer not null default 0,
  embed_model text,
  outline_json text,
  created_by uuid,
  created_at timestamptz not null default now()
);
create index if not exists materials_classroom_idx on materials(classroom_id);

create table if not exists material_chunks (
  id bigserial primary key,
  material_id text not null references materials(material_id) on delete cascade,
  classroom_id text not null references classrooms(classroom_id) on delete cascade,
  position integer not null default 0,
  locator text not null,
  text text not null,
  embedding bytea,
  dims integer
);
create index if not exists material_chunks_material_idx on material_chunks(material_id);
create index if not exists material_chunks_classroom_idx on material_chunks(classroom_id);

create table if not exists ai_insights (
  insight_id text primary key,
  kind text not null,
  scope_type text not null check (scope_type in ('session', 'classroom', 'student')),
  scope_id text not null,
  classroom_id text references classrooms(classroom_id) on delete cascade,
  status text not null default 'queued',
  model text,
  request_json text,
  payload_json text,
  sources_json text,
  error text,
  latency_s double precision,
  created_by uuid,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists ai_insights_scope_idx on ai_insights(scope_type, scope_id);

-- Row level security with no policies: anon and authenticated clients get nothing.
-- The API connects as the database owner and enforces classroom access itself.
alter table schools enable row level security;
alter table school_members enable row level security;
alter table school_classrooms enable row level security;
alter table students enable row level security;
alter table assessments enable row level security;
alter table assessment_items enable row level security;
alter table assessment_scores enable row level security;
alter table materials enable row level security;
alter table material_chunks enable row level security;
alter table ai_insights enable row level security;
