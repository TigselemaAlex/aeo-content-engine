-- Only an admin saves baseline versions. Each save adds the next agency-wide
-- version number and makes it the current one in app_settings.

begin;

create extension if not exists pgtap with schema extensions;

select plan(12);

create temp table saved_version (id uuid);
grant insert, select on saved_version to authenticated;

-- Operator: refused.
set local role authenticated;
set local request.jwt.claims = '{"sub": "22222222-2222-2222-2222-222222222222"}';

select throws_ok(
    $$select public.save_baseline_version('{}', 'note')$$,
    '42501',
    'only admins can save baseline versions',
    'an operator cannot save a baseline version'
);

-- Admin: the seed already has version 1, so the next save is version 2.
set local request.jwt.claims = '{"sub": "11111111-1111-1111-1111-111111111111"}';

select lives_ok(
    $$insert into saved_version
      select public.save_baseline_version('{"captions": {"status": "confirmed"}}', 'second version')$$,
    'an admin saves a baseline version'
);
select is(
    array(select version from public.baseline_spec_versions order by version),
    array[1, 2],
    'the new baseline version follows the seed one'
);
select ok(
    (select spec = '{"captions": {"status": "confirmed"}}'
        and change_note = 'second version'
        and created_by = '11111111-1111-1111-1111-111111111111'
     from public.baseline_spec_versions where id = (select id from saved_version)),
    'a saved baseline version keeps its spec, note and author'
);
select ok(
    (select current_baseline_version_id = (select id from saved_version)
        and updated_by = '11111111-1111-1111-1111-111111111111'
     from public.app_settings),
    'the new baseline version is the current one, and the admin is recorded'
);
select is(
    (select id from public.baseline_spec_versions where version = 1),
    'b0000000-0000-0000-0000-000000000001'::uuid,
    'the seed version is still version 1'
);
select lives_ok(
    $$select public.save_baseline_version('{}', 'third version')$$,
    'a second save works too'
);
select is(
    (select max(version) from public.baseline_spec_versions),
    3,
    'a second save is version 3'
);

-- Arguments.
select throws_ok(
    $$select public.save_baseline_version(null, 'note')$$,
    '22023',
    'spec must be a valid json object',
    'a missing spec is refused'
);
select throws_ok(
    $$select public.save_baseline_version('[]', 'note')$$,
    '22023',
    'spec must be a valid json object',
    'a spec that is not an object is refused'
);
select throws_ok(
    $$select public.save_baseline_version('{}', '')$$,
    '22023',
    'change note is required',
    'saving without a note is refused'
);

-- Without the settings row the new version could not become current, so the
-- save is refused instead of leaving a version nobody uses.
reset role;
delete from public.app_settings;
set local role authenticated;

select throws_ok(
    $$select public.save_baseline_version('{}', 'note')$$,
    'P0002',
    'app settings row is missing',
    'saving without the settings row is an error'
);

select * from finish();

rollback;
