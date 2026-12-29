-- Account approval, invitations, quiz answer keys, mark history, and an activity log.
-- Additive and safe to re-run. Apply BEFORE starting an API version that uses it.

-- A new account can sign in but sees nothing until an admin approves it or it accepts
-- an invitation. Its profile keeps the role 'student', which has no access, meanwhile.
create table if not exists account_requests (
  user_id uuid primary key,
  created_at timestamptz not null default now(),
  decided_at timestamptz,
  decided_by uuid
);

create table if not exists invitations (
  invitation_id text primary key,
  email text not null,
  scope_type text not null check (scope_type in ('classroom', 'school')),
  scope_id text not null,
  role text not null check (role in ('teacher', 'reviewer', 'school_admin', 'coordinator')),
  status text not null default 'pending' check (status in ('pending', 'accepted', 'declined', 'cancelled')),
  invited_by uuid,
  created_at timestamptz not null default now(),
  answered_at timestamptz
);
create index if not exists invitations_email_idx on invitations(lower(email));
create index if not exists invitations_scope_idx on invitations(scope_type, scope_id);

create table if not exists quiz_item_keys (
  item_id text primary key references assessment_items(item_id) on delete cascade,
  options_json text not null,
  correct_index integer not null check (correct_index >= 0)
);

-- Every change to a mark that already existed. The first entry of a mark is not a change.
create table if not exists mark_changes (
  id bigserial primary key,
  assessment_id text not null references assessments(assessment_id) on delete cascade,
  item_id text not null references assessment_items(item_id) on delete cascade,
  student_id text not null references students(student_id) on delete cascade,
  old_marks double precision,
  new_marks double precision,
  reason text not null,
  changed_by uuid,
  changed_at timestamptz not null default now()
);
create index if not exists mark_changes_assessment_idx on mark_changes(assessment_id);
create index if not exists mark_changes_student_idx on mark_changes(student_id);

-- Who did what, for sensitive actions. Holds ids only: no names, marks, or transcript text.
create table if not exists activity_log (
  id bigserial primary key,
  at timestamptz not null default now(),
  user_id uuid,
  action text not null,
  object_type text not null,
  object_id text,
  classroom_id text
);
create index if not exists activity_log_at_idx on activity_log(at);
create index if not exists activity_log_classroom_idx on activity_log(classroom_id);

alter table account_requests enable row level security;
alter table invitations enable row level security;
alter table quiz_item_keys enable row level security;
alter table mark_changes enable row level security;
alter table activity_log enable row level security;

-- An account whose role was changed to 'student' must also lose direct read access.
create or replace function public.interactiq_can_read_classroom(cid text)
returns boolean
language sql
stable
security definer
set search_path = public
as $$
  select public.interactiq_is_admin()
    or (
      exists (select 1 from profiles p where p.user_id = auth.uid() and p.role in ('teacher', 'reviewer'))
      and (
        exists (select 1 from classrooms c where c.classroom_id = cid and c.owner_user_id = auth.uid())
        or exists (
          select 1 from classroom_members m
          where m.classroom_id = cid and m.user_id = auth.uid() and m.role in ('teacher', 'reviewer', 'admin')
        )
      )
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
    or (
      exists (select 1 from profiles p where p.user_id = auth.uid() and p.role in ('teacher', 'reviewer'))
      and exists (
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
      )
    );
$$;
