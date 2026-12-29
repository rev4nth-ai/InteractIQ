-- Auth, ownership, membership, and identity-based RLS.
-- Safe to re-run. Does not drop existing data.

create table if not exists profiles (
  user_id uuid primary key,
  email text,
  display_name text,
  role text not null default 'teacher' check (role in ('admin', 'teacher', 'student', 'reviewer')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

alter table classrooms add column if not exists owner_user_id uuid;
alter table classroom_sessions add column if not exists owner_user_id uuid;
alter table generated_reports add column if not exists owner_user_id uuid;
alter table generated_reports add column if not exists pdf_ref text;

create table if not exists classroom_members (
  classroom_id text not null references classrooms(classroom_id) on delete cascade,
  user_id uuid not null,
  role text not null default 'teacher' check (role in ('admin', 'teacher', 'student', 'reviewer')),
  created_at timestamptz not null default now(),
  primary key (classroom_id, user_id)
);

create index if not exists classrooms_owner_idx on classrooms(owner_user_id);
create index if not exists classroom_sessions_owner_idx on classroom_sessions(owner_user_id);
create index if not exists classroom_members_user_idx on classroom_members(user_id);

alter table profiles enable row level security;
alter table classroom_members enable row level security;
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

-- Direct browser/PostgREST access is denied unless a policy matches.
-- The FastAPI backend uses the database owner role and enforces authorization itself.

create or replace function public.interactiq_is_admin()
returns boolean
language sql
stable
security definer
set search_path = public
as $$
  select exists (
    select 1 from profiles p
    where p.user_id = auth.uid() and p.role = 'admin'
  );
$$;

create or replace function public.interactiq_can_read_classroom(cid text)
returns boolean
language sql
stable
security definer
set search_path = public
as $$
  select public.interactiq_is_admin()
    or exists (
      select 1 from classrooms c
      where c.classroom_id = cid and c.owner_user_id = auth.uid()
    )
    or exists (
      select 1 from classroom_members m
      where m.classroom_id = cid and m.user_id = auth.uid()
    );
$$;

create or replace function public.interactiq_can_read_session(sid text)
returns boolean
language sql
stable
security definer
set search_path = public
as $$
  select public.interactiq_is_admin()
    or exists (
      select 1 from classroom_sessions s
      where s.session_id = sid
        and (
          s.owner_user_id = auth.uid()
          or exists (
            select 1 from classroom_members m
            where m.classroom_id = s.classroom_id
              and m.user_id = auth.uid()
              and m.role in ('teacher', 'reviewer', 'admin')
          )
        )
    );
$$;

drop policy if exists profiles_self_select on profiles;
create policy profiles_self_select on profiles
  for select using (auth.uid() = user_id or public.interactiq_is_admin());

drop policy if exists classrooms_member_select on classrooms;
create policy classrooms_member_select on classrooms
  for select using (public.interactiq_can_read_classroom(classroom_id));

drop policy if exists members_self_select on classroom_members;
create policy members_self_select on classroom_members
  for select using (user_id = auth.uid() or public.interactiq_can_read_classroom(classroom_id));

drop policy if exists sessions_owner_select on classroom_sessions;
create policy sessions_owner_select on classroom_sessions
  for select using (public.interactiq_can_read_session(session_id));

drop policy if exists recording_metadata_session_select on recording_metadata;
create policy recording_metadata_session_select on recording_metadata
  for select using (public.interactiq_can_read_session(session_id));

drop policy if exists speaker_profiles_session_select on speaker_profiles;
create policy speaker_profiles_session_select on speaker_profiles
  for select using (public.interactiq_can_read_session(session_id));

drop policy if exists speaker_embeddings_session_select on speaker_embeddings;
create policy speaker_embeddings_session_select on speaker_embeddings
  for select using (public.interactiq_can_read_session(session_id));

drop policy if exists transcript_segments_session_select on transcript_segments;
create policy transcript_segments_session_select on transcript_segments
  for select using (public.interactiq_can_read_session(session_id));

drop policy if exists speaker_attributions_session_select on speaker_attributions;
create policy speaker_attributions_session_select on speaker_attributions
  for select using (public.interactiq_can_read_session(session_id));

drop policy if exists detected_questions_session_select on detected_questions;
create policy detected_questions_session_select on detected_questions
  for select using (public.interactiq_can_read_session(session_id));

drop policy if exists talk_time_metrics_session_select on talk_time_metrics;
create policy talk_time_metrics_session_select on talk_time_metrics
  for select using (public.interactiq_can_read_session(session_id));

drop policy if exists learning_effectiveness_metrics_session_select on learning_effectiveness_metrics;
create policy learning_effectiveness_metrics_session_select on learning_effectiveness_metrics
  for select using (public.interactiq_can_read_session(session_id));

drop policy if exists video_analysis_session_select on video_analysis;
create policy video_analysis_session_select on video_analysis
  for select using (public.interactiq_can_read_session(session_id));

drop policy if exists processing_jobs_session_select on processing_jobs;
create policy processing_jobs_session_select on processing_jobs
  for select using (public.interactiq_can_read_session(session_id));

drop policy if exists generated_reports_session_select on generated_reports;
create policy generated_reports_session_select on generated_reports
  for select using (public.interactiq_can_read_session(session_id));

drop policy if exists speaker_corrections_session_select on speaker_corrections;
create policy speaker_corrections_session_select on speaker_corrections
  for select using (public.interactiq_can_read_session(session_id));

-- No INSERT/UPDATE/DELETE policies are granted to anon or authenticated roles.
-- Writes stay on the FastAPI backend, which uses the database owner connection.
-- Students can read classroom rows they belong to, but session child tables stay
-- limited to owners, assigned teachers/reviewers, and admins.

-- Private buckets remain private. No public storage policies are created.
-- Object reads happen through the backend after session authorization.
