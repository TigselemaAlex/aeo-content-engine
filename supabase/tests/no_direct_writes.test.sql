-- Nobody writes straight into the tables from the browser: every write goes
-- through functions that check role, assignment and state. Two barriers are
-- tested here: table privileges (anon and signed-in users can only read) and
-- row level security (on in every table, with read policies only).
--
-- The structural checks run over everything in public, so a table, function,
-- sequence or view added later with the wrong privileges fails here even if
-- nobody wrote a test for it.

begin;

create extension if not exists pgtap with schema extensions;

select plan(74);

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

-- anon has no privilege at all, signed-in users only select. has_*_privilege
-- measures what the role can really do, wherever the privilege comes from
-- (granted to the role itself, to PUBLIC or to a role it belongs to).
create temp view table_privileges as
select c.relname as table_name, p.privilege, r.role_name
from pg_class c
cross join unnest(array['SELECT', 'INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER'])
    as p (privilege)
cross join unnest(array['anon', 'authenticated']) as r (role_name)
where c.relnamespace = 'public'::regnamespace
  and c.relkind in ('r', 'p', 'v', 'm', 'f')
  and has_table_privilege(r.role_name, c.oid, p.privilege);

select is_empty(
    $$select table_name || ': ' || privilege from table_privileges where role_name = 'anon'$$,
    'anon has no privileges on public tables'
);
select is_empty(
    $$select table_name || ': ' || privilege from table_privileges
      where role_name = 'authenticated' and privilege <> 'SELECT'$$,
    'signed-in users have no privilege but select on public tables'
);

-- anon calls no function: the API exposes every function in public, and the
-- write functions run with the owner's privileges.
select is_empty(
    $$select p.oid::regprocedure::text from pg_proc p
      where p.pronamespace in ('public'::regnamespace, 'app'::regnamespace)
        and has_function_privilege('anon', p.oid, 'EXECUTE')$$,
    'anon cannot execute any function in public or app'
);

-- A function that runs with the owner's privileges finds tables only by their
-- full name: with an empty search_path, a table with the same name in another
-- schema can never be used in its place.
select is_empty(
    $$select p.oid::regprocedure::text from pg_proc p
      where p.pronamespace in ('public'::regnamespace, 'app'::regnamespace)
        and p.prosecdef
        and not coalesce('search_path=""' = any (p.proconfig), false)$$,
    'every security definer function in public or app has an empty search_path'
);

-- A write function runs as the owner, so the role check is its only barrier:
-- each one in public asks who is calling before anything else.
select is_empty(
    $$select p.oid::regprocedure::text from pg_proc p
      where p.pronamespace = 'public'::regnamespace
        and p.prosecdef
        and p.prosrc !~ 'app\.(is_admin|my_role|is_assigned)\('$$,
    'every security definer function in public checks the caller role'
);

-- In app, running as the owner is only for helpers that read (the permission
-- checks). A helper that writes runs with the privileges of whoever calls it,
-- so it can never write more than the function that uses it.
select is_empty(
    $$select p.oid::regprocedure::text from pg_proc p
      where p.pronamespace = 'app'::regnamespace
        and p.prosecdef
        and p.provolatile = 'v'$$,
    'security definer functions in app only read'
);

-- Nothing in the browser inserts rows, so no sequence is usable from it.
select is_empty(
    $$select c.relname || ': ' || r.role_name from pg_class c
      cross join unnest(array['anon', 'authenticated']) as r (role_name)
      where c.relnamespace = 'public'::regnamespace and c.relkind = 'S'
        and (has_sequence_privilege(r.role_name, c.oid, 'USAGE')
             or has_sequence_privilege(r.role_name, c.oid, 'UPDATE'))$$,
    'anon and signed-in users cannot use any public sequence'
);

-- A view reads as its owner by default, who skips row level security. Every
-- view in public must read with the permissions of whoever queries it.
select is_empty(
    $$select c.relname from pg_class c
      where c.relnamespace = 'public'::regnamespace and c.relkind = 'v'
        and not exists (
            select 1 from unnest(c.reloptions) as o
            where o in ('security_invoker=true', 'security_invoker=on', 'security_invoker=1')
        )$$,
    'every public view uses security_invoker'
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
