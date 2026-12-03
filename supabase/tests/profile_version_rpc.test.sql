-- Only an admin saves profile versions. Each save or roll back adds the next
-- version number for that client and makes it the current one; a roll back
-- copies an older version instead of receiving its content from the browser.

begin;

create extension if not exists pgtap with schema extensions;

select plan(25);

-- Versions saved during the test, by label, so later tests can find them.
create temp table saved_version (label text primary key, id uuid);
grant insert, select on saved_version to authenticated;

-- An archived client that already has a version, to check that neither a save
-- nor a roll back reaches it. Versions cannot be inserted for a client after
-- the fact through the functions, so it is built here with full privileges.
insert into public.clients (id, name)
values ('c0000000-0000-0000-0000-000000000009', 'Archived Co');
insert into public.client_profile_versions
    (id, client_id, version, voice, edit_spec, change_note, source, created_by)
values
    ('a0000000-0000-0000-0000-000000000009', 'c0000000-0000-0000-0000-000000000009', 1,
     '{}', '{}', 'fixture', 'form', '11111111-1111-1111-1111-111111111111');
update public.clients set status = 'archived', archived_at = now()
where id = 'c0000000-0000-0000-0000-000000000009';

-- Operator: both functions are refused.
set local role authenticated;
set local request.jwt.claims = '{"sub": "22222222-2222-2222-2222-222222222222"}';

select throws_ok(
    $$select public.save_profile_version(
        'c0000000-0000-0000-0000-000000000001', '{}', '{}', 'note'
    )$$,
    '42501',
    'only admins can save profile versions',
    'an operator cannot save a profile version'
);
select throws_ok(
    $$select public.rollback_profile_version('a0000000-0000-0000-0000-000000000009', 'note')$$,
    '42501',
    'only admins can roll back profile versions',
    'an operator cannot roll back a profile version'
);

-- Admin: Guidepost starts with no version, so its first save is version 1.
set local request.jwt.claims = '{"sub": "11111111-1111-1111-1111-111111111111"}';

select lives_ok(
    $$insert into saved_version
      select 'first', public.save_profile_version(
          'c0000000-0000-0000-0000-000000000001',
          '{"tone": "warm"}', '{"captions": {"status": "confirmed"}}', 'first version'
      )$$,
    'an admin saves the first profile version'
);
select lives_ok(
    $$insert into saved_version
      select 'second', public.save_profile_version(
          'c0000000-0000-0000-0000-000000000001',
          '{"tone": "direct"}', '{"captions": {"status": "pending"}}', 'second version'
      )$$,
    'an admin saves a second profile version'
);
select is(
    array(select version from public.client_profile_versions
          where client_id = 'c0000000-0000-0000-0000-000000000001' order by version),
    array[1, 2],
    'two saves leave versions 1 and 2'
);
select is(
    (select current_profile_version_id from public.clients
     where id = 'c0000000-0000-0000-0000-000000000001'),
    (select id from saved_version where label = 'second'),
    'the last saved version is the current one'
);
select ok(
    (select voice = '{"tone": "warm"}'
        and edit_spec = '{"captions": {"status": "confirmed"}}'
        and change_note = 'first version'
        and source = 'form'
        and created_by = '11111111-1111-1111-1111-111111111111'
     from public.client_profile_versions
     where id = (select id from saved_version where label = 'first')),
    'a saved version keeps its content, note, source and author'
);

-- Roll back: a copy of version 1 becomes version 3.
select lives_ok(
    $$insert into saved_version
      select 'rollback', public.rollback_profile_version(
          (select id from saved_version where label = 'first'), 'back to the first version'
      )$$,
    'an admin rolls back to an older version'
);
select ok(
    (select v.version = 3
        and v.source = 'rollback'
        and v.change_note = 'back to the first version'
        and v.voice = old.voice
        and v.edit_spec = old.edit_spec
     from public.client_profile_versions v,
          public.client_profile_versions old
     where v.id = (select id from saved_version where label = 'rollback')
       and old.id = (select id from saved_version where label = 'first')),
    'a roll back copies the old content into the next version'
);
select is(
    (select current_profile_version_id from public.clients
     where id = 'c0000000-0000-0000-0000-000000000001'),
    (select id from saved_version where label = 'rollback'),
    'the rolled back copy is the current version'
);
select throws_ok(
    $$select public.rollback_profile_version(
        (select id from saved_version where label = 'rollback'), 'again'
    )$$,
    '55000',
    'version matches the current one',
    'rolling back to the current version is an error'
);
select throws_ok(
    $$select public.rollback_profile_version(
        (select id from saved_version where label = 'first'), 'again'
    )$$,
    '55000',
    'version matches the current one',
    'rolling back to an older version with the current content is an error'
);

-- Editing the client leaves its status and current version alone.
select lives_ok(
    $$select public.upsert_client(
        'c0000000-0000-0000-0000-000000000001', 'Guidepost Marketing', 'en-US',
        '{linkedin,x}', null, null, null, true, false
    )$$,
    'an admin edits a client that has profile versions'
);
select ok(
    (select status = 'active'
        and current_profile_version_id = (select id from saved_version where label = 'rollback')
     from public.clients where id = 'c0000000-0000-0000-0000-000000000001'),
    'editing a client keeps its status and current version'
);

-- Missing and archived clients, missing versions.
select throws_ok(
    $$select public.save_profile_version(
        '00000000-0000-0000-0000-000000000000', '{}', '{}', 'note'
    )$$,
    'P0002',
    'client not found',
    'saving for a missing client is an error'
);
select throws_ok(
    $$select public.rollback_profile_version('00000000-0000-0000-0000-000000000000', 'note')$$,
    'P0002',
    'profile version not found',
    'rolling back to a missing version is an error'
);
select throws_ok(
    $$select public.save_profile_version(
        'c0000000-0000-0000-0000-000000000009', '{}', '{}', 'note'
    )$$,
    '55000',
    'client is archived',
    'saving for an archived client is an error'
);
select throws_ok(
    $$select public.rollback_profile_version('a0000000-0000-0000-0000-000000000009', 'note')$$,
    '55000',
    'client is archived',
    'rolling back for an archived client is an error'
);

-- Arguments: voice and Edit Spec are JSON objects, and every version has a note.
select throws_ok(
    $$select public.save_profile_version(
        'c0000000-0000-0000-0000-000000000001', null, '{}', 'note'
    )$$,
    '22023',
    'voice must be a valid json object',
    'a missing voice is refused'
);
select throws_ok(
    $$select public.save_profile_version(
        'c0000000-0000-0000-0000-000000000001', '[]', '{}', 'note'
    )$$,
    '22023',
    'voice must be a valid json object',
    'a voice that is not an object is refused'
);
select throws_ok(
    $$select public.save_profile_version(
        'c0000000-0000-0000-0000-000000000001', '{}', '"spec"', 'note'
    )$$,
    '22023',
    'edit spec must be a valid json object',
    'an Edit Spec that is not an object is refused'
);
select throws_ok(
    $$select public.save_profile_version(
        'c0000000-0000-0000-0000-000000000001', '{}', '{}', '  '
    )$$,
    '22023',
    'change note is required',
    'saving without a note is refused'
);
select throws_ok(
    $$select public.rollback_profile_version(
        (select id from saved_version where label = 'first'), null
    )$$,
    '22023',
    'change note is required',
    'rolling back without a note is refused'
);

-- The helper that numbers versions is reachable only through the two functions
-- above, never directly, not even by an admin.
select ok(
    not has_function_privilege(
        'authenticated', 'app.insert_profile_version(uuid, jsonb, jsonb, text, text)', 'execute'
    ),
    'signed-in users cannot execute the version helper'
);
select throws_ok(
    $$select app.insert_profile_version(
        'c0000000-0000-0000-0000-000000000001', '{}', '{}', 'note', 'form'
    )$$,
    '42501',
    'permission denied for function insert_profile_version',
    'an admin cannot call the version helper directly'
);

select * from finish();

rollback;
