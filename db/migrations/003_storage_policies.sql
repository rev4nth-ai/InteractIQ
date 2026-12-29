-- Keep InteractIQ media buckets inaccessible to anon/authenticated clients.
-- Service-role and database-owner access continue to bypass RLS.
-- Safe to re-run. Does not delete objects.

alter table storage.objects enable row level security;

drop policy if exists interactiq_private_no_client on storage.objects;
create policy interactiq_private_no_client
on storage.objects
as restrictive
for all
to anon, authenticated
using (
  bucket_id not in ('interactiq-audio', 'interactiq-video', 'interactiq-reports')
)
with check (
  bucket_id not in ('interactiq-audio', 'interactiq-video', 'interactiq-reports')
);
