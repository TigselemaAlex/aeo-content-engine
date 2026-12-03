-- What each role can read. Every test file runs inside a transaction that is
-- rolled back at the end, so the extra rows below and the pgTAP extension never
-- stay in the database.
--
-- Fixtures on top of the seed: Guidepost (assigned to the seed operator and
-- reviewer) and a second client nobody is assigned to, each with a profile
-- version, a brand asset and an example. Without the second client "sees only
-- their clients" could not be told apart from "sees every client".
--
-- To act as a user, a test switches to the role signed-in users get and puts
-- their id in the token claims, which is what auth.uid() reads. "reset role"
-- goes back to the database owner, who skips row level security.

begin;

create extension if not exists pgtap with schema extensions;

select plan(40);

insert into public.clients (id, name)
values ('c0000000-0000-0000-0000-000000000002', 'Unassigned Co');

insert into public.client_profile_versions (client_id, version, voice, edit_spec, change_note, source, created_by)
values
    ('c0000000-0000-0000-0000-000000000001', 1, '{}', '{}', 'fixture', 'form', '11111111-1111-1111-1111-111111111111'),
    ('c0000000-0000-0000-0000-000000000002', 1, '{}', '{}', 'fixture', 'form', '11111111-1111-1111-1111-111111111111');

insert into public.brand_assets (client_id, kind, name, storage_key, mime_type, size_bytes)
values
    ('c0000000-0000-0000-0000-000000000001', 'logo', 'Logo', 'brand/fixture/1.png', 'image/png', 1),
    ('c0000000-0000-0000-0000-000000000002', 'logo', 'Logo', 'brand/fixture/2.png', 'image/png', 1);

insert into public.profile_examples (client_id, piece_type, external_content, note, created_by)
values
    ('c0000000-0000-0000-0000-000000000001', 'post', '{"text": "fixture"}', 'fixture', '11111111-1111-1111-1111-111111111111'),
    ('c0000000-0000-0000-0000-000000000002', 'post', '{"text": "fixture"}', 'fixture', '11111111-1111-1111-1111-111111111111');

-- Rows per table that a user with no access must see: none at all.
-- security_invoker makes the view read with the permissions of whoever queries
-- it; by default a view reads as its owner, who skips row level security.
create temp view row_counts with (security_invoker = true) as
select
    (select count(*) from public.profiles)::int as profiles,
    (select count(*) from public.client_assignments)::int as client_assignments,
    (select count(*) from public.app_settings)::int as app_settings,
    (select count(*) from public.clients)::int as clients,
    (select count(*) from public.client_profile_versions)::int as client_profile_versions,
    (select count(*) from public.brand_assets)::int as brand_assets,
    (select count(*) from public.profile_examples)::int as profile_examples,
    (select count(*) from public.baseline_spec_versions)::int as baseline_spec_versions;
grant select on row_counts to authenticated;

-- Operator: only the assigned client and what hangs from it.
set local role authenticated;
set local request.jwt.claims = '{"sub": "22222222-2222-2222-2222-222222222222"}';

select results_eq(
    'select name from public.clients order by name',
    array['Guidepost Marketing'],
    'operator sees only the assigned client'
);
select is_empty(
    $$select 1 from public.clients where id = 'c0000000-0000-0000-0000-000000000002'$$,
    'operator cannot read an unassigned client by id'
);
select results_eq(
    'select distinct client_id from public.client_profile_versions',
    $$values ('c0000000-0000-0000-0000-000000000001'::uuid)$$,
    'operator sees profile versions of the assigned client only'
);
select results_eq(
    'select distinct client_id from public.brand_assets',
    $$values ('c0000000-0000-0000-0000-000000000001'::uuid)$$,
    'operator sees brand assets of the assigned client only'
);
select results_eq(
    'select distinct client_id from public.profile_examples',
    $$values ('c0000000-0000-0000-0000-000000000001'::uuid)$$,
    'operator sees examples of the assigned client only'
);
select results_eq(
    'select user_id from public.client_assignments',
    $$values ('22222222-2222-2222-2222-222222222222'::uuid)$$,
    'operator sees only their own assignment'
);
select is((select count(*)::int from public.app_settings), 1, 'operator reads the settings');
select is((select count(*)::int from public.profiles), 3, 'operator reads every profile');
select is((select count(*)::int from public.baseline_spec_versions), 1, 'operator reads the baseline rules');

-- Video reviewer: the assigned client and its profile (clips follow the Edit
-- Spec), but neither examples nor settings.
set local request.jwt.claims = '{"sub": "33333333-3333-3333-3333-333333333333"}';

select results_eq(
    'select name from public.clients order by name',
    array['Guidepost Marketing'],
    'reviewer sees only the assigned client'
);
select results_eq(
    'select distinct client_id from public.client_profile_versions',
    $$values ('c0000000-0000-0000-0000-000000000001'::uuid)$$,
    'reviewer sees profile versions of the assigned client only'
);
select results_eq(
    'select distinct client_id from public.brand_assets',
    $$values ('c0000000-0000-0000-0000-000000000001'::uuid)$$,
    'reviewer sees brand assets of the assigned client only'
);
select is_empty('select 1 from public.profile_examples', 'reviewer sees no examples');
select results_eq(
    'select user_id from public.client_assignments',
    $$values ('33333333-3333-3333-3333-333333333333'::uuid)$$,
    'reviewer sees only their own assignment'
);
select is_empty('select 1 from public.app_settings', 'reviewer does not read the settings');
select is((select count(*)::int from public.profiles), 3, 'reviewer reads every profile');
select is((select count(*)::int from public.baseline_spec_versions), 1, 'reviewer reads the baseline rules');

-- Admin: everything, with no assignments of their own.
set local request.jwt.claims = '{"sub": "11111111-1111-1111-1111-111111111111"}';

select results_eq(
    'select name from public.clients order by name',
    array['Guidepost Marketing', 'Unassigned Co'],
    'admin sees every client'
);
select is((select count(*)::int from public.client_profile_versions), 2, 'admin sees every profile version');
select is((select count(*)::int from public.brand_assets), 2, 'admin sees every brand asset');
select is((select count(*)::int from public.profile_examples), 2, 'admin sees every example');
select is((select count(*)::int from public.client_assignments), 2, 'admin sees every assignment');
select is((select count(*)::int from public.app_settings), 1, 'admin reads the settings');
select is((select count(*)::int from public.profiles), 3, 'admin reads every profile');
select is((select count(*)::int from public.baseline_spec_versions), 1, 'admin reads the baseline rules');

-- A valid token whose user has no profile sees nothing.
set local request.jwt.claims = '{"sub": "99999999-9999-9999-9999-999999999999"}';

select results_eq(
    'select * from row_counts',
    $$values (0, 0, 0, 0, 0, 0, 0, 0)$$,
    'a user without a profile sees no rows in any table'
);

-- A deactivated user loses access at once, even with a session still open.
reset role;
update public.profiles set is_active = false where id = '22222222-2222-2222-2222-222222222222';
set local role authenticated;
set local request.jwt.claims = '{"sub": "22222222-2222-2222-2222-222222222222"}';

select results_eq(
    'select * from row_counts',
    $$values (0, 0, 0, 0, 0, 0, 0, 0)$$,
    'a deactivated operator sees no rows in any table'
);

-- Requests without a session (the public anon key) cannot read any table.
reset role;
set local role anon;

select throws_ok(
    format('select 1 from public.%I', t),
    '42501',
    format('permission denied for table %s', t),
    format('anon cannot read %s', t)
)
from unnest(array[
    'profiles', 'client_assignments', 'app_settings', 'clients',
    'client_profile_versions', 'brand_assets', 'profile_examples',
    'baseline_spec_versions'
]) as t;

-- ...nor call the helper functions behind the policies.
select throws_ok(
    'select app.my_role()',
    '42501',
    'permission denied for schema app',
    'anon cannot call the permission helpers'
);

-- Helpers answer per user, so the write functions can reuse them.
reset role;
update public.profiles set is_active = true where id = '22222222-2222-2222-2222-222222222222';
set local role authenticated;

set local request.jwt.claims = '{"sub": "11111111-1111-1111-1111-111111111111"}';
select is(app.is_admin(), true, 'is_admin is true for the admin');
set local request.jwt.claims = '{"sub": "22222222-2222-2222-2222-222222222222"}';
select is(app.is_admin(), false, 'is_admin is false for the operator');
select is(
    app.is_assigned('c0000000-0000-0000-0000-000000000002'),
    false,
    'is_assigned is false for a client the operator is not assigned to'
);
set local request.jwt.claims = '{"sub": "99999999-9999-9999-9999-999999999999"}';
select is(app.is_admin(), false, 'is_admin is false, not null, for a user without a profile');

select * from finish();

rollback;
