-- Ground-truth annotations. Safe to re-run. Does not modify existing predictions.
-- Annotation JSON stays in this table; media binaries stay out of PostgreSQL.

create table if not exists ground_truth_annotations (
  session_id text primary key references classroom_sessions(session_id) on delete cascade,
  annotation_version text not null default '1.0',
  review_status text not null default 'draft',
  annotator text,
  payload_json text not null,
  updated_at timestamptz not null default now()
);

alter table ground_truth_annotations enable row level security;

drop policy if exists ground_truth_session_select on ground_truth_annotations;
create policy ground_truth_session_select on ground_truth_annotations
  for select using (public.interactiq_can_read_session(session_id));
