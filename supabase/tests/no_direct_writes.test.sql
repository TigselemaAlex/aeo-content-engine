-- Nobody writes straight into the tables from the browser: every write goes
-- through functions that check role, assignment and state. Two barriers are
-- tested here: table privileges (anon and signed-in users can only read) and
-- row level security (on in every table, with read policies only).
--
-- The structural checks run over every table in public, so a table added later
-- without row level security, with a write policy or with write privileges
-- fails here even if nobody wrote a test for it.

begin;

create extension if not exists pgtap with schema extensions;

select plan(68);

-- Every table in public has row level security on.
select is_empty(
    $$select tablename from pg_tables where schemaname = 'public' and not rowsecurity$$,
    'every public table has row level security on'
);

-- Policies only read; insert, update and delete have no policy to pass.
select is_empty(
    $$select tablename || '.' || policyname from pg_policies
      where schemaname = 'public' and cmd <> 'SELECT'$$,
    'no public table has an insert, update or delete policy'
);

-- anon has no privilege at all, signed-in users only select.
select is_empty(
    $$select table_name || ': ' || privilege_type from information_schema.role_table_grants
      where table_schema = 'public' and grantee = 'anon'$$,
    'anon has no privileges on public tables'
);
select is_empty(
    $$select table_name || ': ' || privilege_type from information_schema.role_table_grants
      where table_schema = 'public' and grantee = 'authenticated' and privilege_type <> 'SELECT'$$,
    'signed-in users have no privilege but select on public tables'
);

-- Every write, on every table, fails for the admin (the most trusted user) and
-- for anon. update needs a real column of each table.
create temp table write_targets (table_name text, column_name text);
insert into write_targets values
    ('profiles', 'full_name'),
    ('client_assignments', 'created_at'),
    ('app_settings', 'updated_at'),
    ('clients', 'name'),
    ('client_profile_versions', 'change_note'),
    ('brand_assets', 'name'),
    ('profile_examples', 'note'),
    ('baseline_spec_versions', 'change_note');

create temp table write_statements (action text, table_name text, statement text);
insert into write_statements
select 'insert into', table_name, format('insert into public.%I default values', table_name)
from write_targets
union all
select 'update', table_name, format('update public.%I set %I = %I', table_name, column_name, column_name)
from write_targets
union all
select 'delete from', table_name, format('delete from public.%I', table_name)
from write_targets
union all
select 'truncate', table_name, format('truncate public.%I', table_name)
from write_targets;
grant select on write_statements to anon, authenticated;

-- 42501 is "insufficient privilege": the write is refused before it touches
-- any row, so no constraint or trigger gets the chance to answer instead.
set local role authenticated;
set local request.jwt.claims = '{"sub": "11111111-1111-1111-1111-111111111111"}';

select throws_ok(
    statement,
    '42501',
    format('permission denied for table %s', table_name),
    format('admin cannot %s %s directly', action, table_name)
)
from write_statements;

reset role;
set local role anon;

select throws_ok(
    statement,
    '42501',
    format('permission denied for table %s', table_name),
    format('anon cannot %s %s', action, table_name)
)
from write_statements;

select * from finish();

rollback;
