create table public.bara_dashboard (
  id smallint primary key check (id = 1),
  payload jsonb not null check (jsonb_typeof(payload->'days') = 'object')
);
alter table public.bara_dashboard enable row level security;
revoke all on public.bara_dashboard from anon, authenticated;
grant select on public.bara_dashboard to anon, authenticated;
grant select, insert, update on public.bara_dashboard to service_role;
create policy "Read public Bara snapshot" on public.bara_dashboard
  for select to anon, authenticated using (true);
