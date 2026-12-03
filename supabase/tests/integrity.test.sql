-- Rules the database enforces on every write, whoever makes it: the worker,
-- the seed and Studio write with full privileges and skip row level security,
-- so these checks run as the database owner. Each test names the constraint
-- or the trigger it expects, so a write refused for another reason fails.

begin;

create extension if not exists pgtap with schema extensions;

select plan(16);

-- Fixtures: one profile version for Guidepost and a second client with its own.
insert into public.clients (id, name)
values ('c0000000-0000-0000-0000-000000000002', 'Unassigned Co');

insert into public.client_profile_versions (id, client_id, version, voice, edit_spec, change_note, source, created_by)
values
    ('a0000000-0000-0000-0000-000000000001', 'c0000000-0000-0000-0000-000000000001', 1, '{}', '{}', 'fixture', 'form', '11111111-1111-1111-1111-111111111111'),
    ('a0000000-0000-0000-0000-000000000002', 'c0000000-0000-0000-0000-000000000002', 1, '{}', '{}', 'fixture', 'form', '11111111-1111-1111-1111-111111111111');

-- Versions are never edited, deleted or emptied, not even by the owner.
-- truncate needs cascade because other tables point to both version tables:
-- without it Postgres refuses for that reason before the trigger runs.
select throws_ok(
    $$update public.baseline_spec_versions set change_note = 'edited'$$,
    'P0001',
    'baseline_spec_versions rows are immutable: insert a new version instead',
    'baseline versions cannot be updated'
);
select throws_ok(
    'delete from public.baseline_spec_versions',
    'P0001',
    'baseline_spec_versions rows are immutable: insert a new version instead',
    'baseline versions cannot be deleted'
);
select throws_ok(
    'truncate public.baseline_spec_versions cascade',
    'P0001',
    'baseline_spec_versions rows are immutable: insert a new version instead',
    'baseline versions cannot be truncated'
);
select throws_ok(
    $$update public.client_profile_versions set change_note = 'edited'$$,
    'P0001',
    'client_profile_versions rows are immutable: insert a new version instead',
    'profile versions cannot be updated'
);
select throws_ok(
    'delete from public.client_profile_versions',
    'P0001',
    'client_profile_versions rows are immutable: insert a new version instead',
    'profile versions cannot be deleted'
);
select throws_ok(
    'truncate public.client_profile_versions cascade',
    'P0001',
    'client_profile_versions rows are immutable: insert a new version instead',
    'profile versions cannot be truncated'
);

-- A client's current version must be one of its own versions.
select lives_ok(
    $$update public.clients set current_profile_version_id = 'a0000000-0000-0000-0000-000000000001'
      where id = 'c0000000-0000-0000-0000-000000000001'$$,
    'a client accepts its own version as current'
);
select throws_ok(
    $$update public.clients set current_profile_version_id = 'a0000000-0000-0000-0000-000000000002'
      where id = 'c0000000-0000-0000-0000-000000000001'$$,
    '23503',
    'insert or update on table "clients" violates foreign key constraint "clients_current_profile_version_fkey"',
    'a client rejects another client''s version as current'
);

-- An archived client has an archive date, and an active one has none.
select throws_ok(
    $$update public.clients set status = 'archived' where id = 'c0000000-0000-0000-0000-000000000002'$$,
    '23514',
    'new row for relation "clients" violates check constraint "clients_check"',
    'an archived client needs archived_at'
);
select throws_ok(
    $$update public.clients set archived_at = now() where id = 'c0000000-0000-0000-0000-000000000002'$$,
    '23514',
    'new row for relation "clients" violates check constraint "clients_check"',
    'an active client cannot have archived_at'
);
select lives_ok(
    $$update public.clients set status = 'archived', archived_at = now()
      where id = 'c0000000-0000-0000-0000-000000000002'$$,
    'a client archived with its date is accepted'
);

-- An example comes from the history or is external content, exactly one.
select throws_ok(
    $$insert into public.profile_examples (client_id, piece_type, note, created_by)
      values ('c0000000-0000-0000-0000-000000000001', 'post', 'empty',
              '11111111-1111-1111-1111-111111111111')$$,
    '23514',
    'new row for relation "profile_examples" violates check constraint "profile_examples_check"',
    'an example with neither source is rejected'
);
select throws_ok(
    $$insert into public.profile_examples (client_id, piece_type, external_content, note, created_by)
      values ('c0000000-0000-0000-0000-000000000001', 'post', 'null', 'json null',
              '11111111-1111-1111-1111-111111111111')$$,
    '23514',
    'new row for relation "profile_examples" violates check constraint "profile_examples_check"',
    'an external example whose content is JSON null counts as empty'
);
select throws_ok(
    $$insert into public.profile_examples (client_id, piece_type, piece_version_id, external_content, note, created_by)
      values ('c0000000-0000-0000-0000-000000000001', 'post', gen_random_uuid(), '{"text": "x"}', 'both',
              '11111111-1111-1111-1111-111111111111')$$,
    '23514',
    'new row for relation "profile_examples" violates check constraint "profile_examples_check"',
    'an example with both sources is rejected'
);
select lives_ok(
    $$insert into public.profile_examples (client_id, piece_type, piece_version_id, note, created_by)
      values ('c0000000-0000-0000-0000-000000000001', 'post', gen_random_uuid(), 'history',
              '11111111-1111-1111-1111-111111111111')$$,
    'an example from the history is accepted'
);
select lives_ok(
    $$insert into public.profile_examples (client_id, piece_type, external_content, note, created_by)
      values ('c0000000-0000-0000-0000-000000000001', 'post', '{"text": "x"}', 'external',
              '11111111-1111-1111-1111-111111111111')$$,
    'an external example is accepted'
);

select * from finish();

rollback;
