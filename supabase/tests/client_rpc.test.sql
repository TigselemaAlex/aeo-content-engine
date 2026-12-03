-- Only an admin creates, edits, archives and restores clients, and each change
-- happens only from the expected state: an archived client is not edited, and
-- archiving or restoring twice is an error, not a silent success.

begin;

create extension if not exists pgtap with schema extensions;

select plan(22);

-- The new client gets a random id; the tests that follow read it from here.
create temp table created_client (id uuid);
grant insert, select on created_client to authenticated;

-- Operator: every client function is refused before it reads its arguments.
set local role authenticated;
set local request.jwt.claims = '{"sub": "22222222-2222-2222-2222-222222222222"}';

select throws_ok(
    $$select public.upsert_client(null, 'Acme', 'en-US', '{}', null, null, null, false, false)$$,
    '42501',
    'only admins can save clients',
    'an operator cannot save a client'
);
select throws_ok(
    $$select public.archive_client('c0000000-0000-0000-0000-000000000001')$$,
    '42501',
    'only admins can archive clients',
    'an operator cannot archive a client'
);
select throws_ok(
    $$select public.restore_client('c0000000-0000-0000-0000-000000000001')$$,
    '42501',
    'only admins can restore clients',
    'an operator cannot restore a client'
);

-- Admin: create, edit, archive and restore.
set local request.jwt.claims = '{"sub": "11111111-1111-1111-1111-111111111111"}';

select lives_ok(
    $$insert into created_client
      select public.upsert_client(
          null, 'Acme', 'es-ES', '{linkedin}', 'wordpress', '{"clip": 2}', 3.50, true, false
      )$$,
    'an admin creates a client'
);
select ok(
    (select name = 'Acme'
        and status = 'active'
        and archived_at is null
        and output_language = 'es-ES'
        and post_platforms = '{linkedin}'
        and blog_platform = 'wordpress'
        and piece_mix = '{"clip": 2}'
        and cost_cap_per_video_usd = 3.50
        and video_review_enabled
        and not broll_enabled
     from public.clients where id = (select id from created_client)),
    'the new client is active and keeps every field'
);

select is(
    public.upsert_client(
        (select id from created_client), '  Acme Corp ', 'en-US', '{linkedin,x}', null, null, null, false, true
    ),
    (select id from created_client),
    'editing a client returns its id'
);
select ok(
    (select name = 'Acme Corp'
        and output_language = 'en-US'
        and post_platforms = '{linkedin,x}'
        and blog_platform is null
        and piece_mix is null
        and cost_cap_per_video_usd is null
        and not video_review_enabled
        and broll_enabled
     from public.clients where id = (select id from created_client)),
    'editing a client replaces every field and trims the name'
);

select lives_ok(
    $$select public.archive_client((select id from created_client))$$,
    'an admin archives a client'
);
select ok(
    (select status = 'archived' and archived_at is not null
     from public.clients where id = (select id from created_client)),
    'an archived client has its archive date'
);
select throws_ok(
    $$select public.upsert_client(
        (select id from created_client), 'Acme', 'en-US', '{}', null, null, null, false, false
    )$$,
    '55000',
    'client is archived',
    'an archived client cannot be edited'
);
select throws_ok(
    $$select public.archive_client((select id from created_client))$$,
    '55000',
    'client is already archived',
    'archiving twice is an error'
);

select lives_ok(
    $$select public.restore_client((select id from created_client))$$,
    'an admin restores a client'
);
select ok(
    (select status = 'active' and archived_at is null
     from public.clients where id = (select id from created_client)),
    'a restored client is active again, without archive date'
);
select throws_ok(
    $$select public.restore_client((select id from created_client))$$,
    '55000',
    'client is already active',
    'restoring an active client is an error'
);

-- A client that does not exist.
select throws_ok(
    $$select public.upsert_client(
        '00000000-0000-0000-0000-000000000000', 'Ghost', 'en-US', '{}', null, null, null, false, false
    )$$,
    'P0002',
    'client not found',
    'editing a missing client is an error'
);
select throws_ok(
    $$select public.archive_client('00000000-0000-0000-0000-000000000000')$$,
    'P0002',
    'client not found',
    'archiving a missing client is an error'
);
select throws_ok(
    $$select public.restore_client('00000000-0000-0000-0000-000000000000')$$,
    'P0002',
    'client not found',
    'restoring a missing client is an error'
);

-- A client always has a name.
select throws_ok(
    $$select public.upsert_client(null, '   ', 'en-US', '{}', null, null, null, false, false)$$,
    '22023',
    'name is required',
    'a blank name is refused'
);
select throws_ok(
    $$select public.upsert_client(null, null, 'en-US', '{}', null, null, null, false, false)$$,
    '22023',
    'name is required',
    'a missing name is refused'
);

-- The table checks still refuse bad values that reach it through the function.
-- Their codes are part of the error convention: 23514 means a value outside
-- what the table allows.
select throws_ok(
    $$select public.upsert_client(null, 'Acme', 'en-US', '{tiktok}', null, null, null, false, false)$$,
    '23514',
    'new row for relation "clients" violates check constraint "clients_post_platforms_check"',
    'a platform outside the list is refused'
);
select throws_ok(
    $$select public.upsert_client(null, 'Acme', 'en-US', '{}', null, '"abc"', null, false, false)$$,
    '23514',
    'new row for relation "clients" violates check constraint "clients_piece_mix_check"',
    'a piece mix that is not an object is refused'
);

-- A deactivated admin with a session still open writes nothing.
reset role;
update public.profiles set is_active = false
where id = '11111111-1111-1111-1111-111111111111';
set local role authenticated;

select throws_ok(
    $$select public.upsert_client(null, 'Acme', 'en-US', '{}', null, null, null, false, false)$$,
    '42501',
    'only admins can save clients',
    'a deactivated admin cannot save a client'
);

select * from finish();

rollback;