-- Who can read what, and nobody writes straight into the tables.
--
-- Two barriers. Table privileges decide which actions a role may attempt at
-- all; row level security then filters which rows each user gets back.
-- Supabase grants every action on every table to anon (requests without a
-- session) and authenticated (signed-in users), including truncate, which row
-- level security does not stop. So the browser keeps only select, and every
-- write goes through functions that check role, assignment and state.
-- The worker uses the service role, which keeps its privileges and skips row
-- level security.

revoke all on table
    public.profiles,
    public.client_assignments,
    public.app_settings,
    public.clients,
    public.client_profile_versions,
    public.brand_assets,
    public.profile_examples,
    public.baseline_spec_versions
from anon, authenticated;

grant select on table
    public.profiles,
    public.client_assignments,
    public.app_settings,
    public.clients,
    public.client_profile_versions,
    public.brand_assets,
    public.profile_examples,
    public.baseline_spec_versions
to authenticated;

-- Tables created later start closed too: each one has to grant select and
-- write its policies on purpose, instead of being open until someone notices.
alter default privileges for role postgres in schema public
    revoke all on tables from anon, authenticated;

alter table public.profiles enable row level security;
alter table public.client_assignments enable row level security;
alter table public.app_settings enable row level security;
alter table public.clients enable row level security;
alter table public.client_profile_versions enable row level security;
alter table public.brand_assets enable row level security;
alter table public.profile_examples enable row level security;
alter table public.baseline_spec_versions enable row level security;

-- Only read policies. With row level security on and no insert, update or
-- delete policy, those actions are denied for every signed-in user.
-- (select app.my_role()) and (select app.is_admin()) are wrapped in a select so
-- Postgres runs them once per query instead of once per row. is_assigned takes
-- a column of the row, so it runs per row.

-- Every active user reads every profile: the app shows who uploaded, commented
-- or approved. Emails are work addresses of the agency team.
create policy profiles_select on public.profiles
for select to authenticated
using ((select app.my_role()) is not null);

-- Admins read every assignment; operators and reviewers only their own.
create policy client_assignments_select on public.client_assignments
for select to authenticated
using (
    (select app.is_admin())
    or (user_id = (select auth.uid()) and (select app.my_role()) is not null)
);

-- Operators need the default piece mix and cost cap when creating a job;
-- video reviewers never create jobs.
create policy app_settings_select on public.app_settings
for select to authenticated
using ((select app.my_role()) in ('admin', 'operator'));

create policy clients_select on public.clients
for select to authenticated
using ((select app.is_admin()) or app.is_assigned(id));

-- Video reviewers read the profile too: the Edit Spec says how clips are cut.
create policy client_profile_versions_select on public.client_profile_versions
for select to authenticated
using ((select app.is_admin()) or app.is_assigned(client_id));

create policy brand_assets_select on public.brand_assets
for select to authenticated
using ((select app.is_admin()) or app.is_assigned(client_id));

-- Examples feed the text pieces, which video reviewers do not work on.
create policy profile_examples_select on public.profile_examples
for select to authenticated
using (
    (select app.is_admin())
    or ((select app.my_role()) = 'operator' and app.is_assigned(client_id))
);

-- The agency rules apply to every client, so every active user reads them.
create policy baseline_spec_versions_select on public.baseline_spec_versions
for select to authenticated
using ((select app.my_role()) is not null);
