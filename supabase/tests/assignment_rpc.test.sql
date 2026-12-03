-- Only an admin assigns people to clients, and only operators and video
-- reviewers, active, to active clients. Assigning or removing twice is
-- harmless, and removing always works.

begin;

create extension if not exists pgtap with schema extensions;

select plan(20);

-- A client nobody is assigned to, and an archived client the operator is still
-- assigned to (assignments are not removed when a client is archived).
insert into public.clients (id, name)
values
    ('c0000000-0000-0000-0000-000000000008', 'New Co'),
    ('c0000000-0000-0000-0000-000000000009', 'Archived Co');
insert into public.client_assignments (client_id, user_id, created_by)
values ('c0000000-0000-0000-0000-000000000009', '22222222-2222-2222-2222-222222222222',
        '11111111-1111-1111-1111-111111111111');
update public.clients set status = 'archived', archived_at = now()
where id = 'c0000000-0000-0000-0000-000000000009';

-- Operator: refused.
set local role authenticated;
set local request.jwt.claims = '{"sub": "22222222-2222-2222-2222-222222222222"}';

select throws_ok(
    $$select public.set_assignment(
        'c0000000-0000-0000-0000-000000000008', '22222222-2222-2222-2222-222222222222', true
    )$$,
    '42501',
    'only admins can change assignments',
    'an operator cannot change assignments'
);

-- Admin: assign.
set local request.jwt.claims = '{"sub": "11111111-1111-1111-1111-111111111111"}';

select lives_ok(
    $$select public.set_assignment(
        'c0000000-0000-0000-0000-000000000008', '22222222-2222-2222-2222-222222222222', true
    )$$,
    'an admin assigns an operator'
);
select ok(
    exists (select 1 from public.client_assignments
            where client_id = 'c0000000-0000-0000-0000-000000000008'
              and user_id = '22222222-2222-2222-2222-222222222222'
              and created_by = '11111111-1111-1111-1111-111111111111'),
    'the assignment is saved with the admin who made it'
);
select lives_ok(
    $$select public.set_assignment(
        'c0000000-0000-0000-0000-000000000008', '22222222-2222-2222-2222-222222222222', true
    )$$,
    'assigning twice is not an error'
);
select is(
    (select count(*)::integer from public.client_assignments
     where client_id = 'c0000000-0000-0000-0000-000000000008'
       and user_id = '22222222-2222-2222-2222-222222222222'),
    1,
    'assigning twice leaves a single assignment'
);
select lives_ok(
    $$select public.set_assignment(
        'c0000000-0000-0000-0000-000000000008', '33333333-3333-3333-3333-333333333333', true
    )$$,
    'an admin assigns a video reviewer'
);
select ok(
    exists (select 1 from public.client_assignments
            where client_id = 'c0000000-0000-0000-0000-000000000008'
              and user_id = '33333333-3333-3333-3333-333333333333'),
    'the video reviewer assignment is saved'
);

-- Who and where cannot be assigned.
select throws_ok(
    $$select public.set_assignment(
        'c0000000-0000-0000-0000-000000000008', '11111111-1111-1111-1111-111111111111', true
    )$$,
    '22023',
    'only operators and video reviewers can be assigned',
    'an admin cannot be assigned'
);
select throws_ok(
    $$select public.set_assignment(
        '00000000-0000-0000-0000-000000000000', '22222222-2222-2222-2222-222222222222', true
    )$$,
    'P0002',
    'client not found',
    'assigning to a missing client is an error'
);
select throws_ok(
    $$select public.set_assignment(
        'c0000000-0000-0000-0000-000000000008', '00000000-0000-0000-0000-000000000000', true
    )$$,
    'P0002',
    'user not found',
    'assigning a missing user is an error'
);
select throws_ok(
    $$select public.set_assignment(
        'c0000000-0000-0000-0000-000000000009', '33333333-3333-3333-3333-333333333333', true
    )$$,
    '55000',
    'client is archived',
    'assigning to an archived client is an error'
);
select throws_ok(
    $$select public.set_assignment(
        'c0000000-0000-0000-0000-000000000008', '22222222-2222-2222-2222-222222222222', null
    )$$,
    '22023',
    'assigned must be true or false',
    'a missing assigned flag is refused'
);

-- Remove.
select lives_ok(
    $$select public.set_assignment(
        'c0000000-0000-0000-0000-000000000008', '22222222-2222-2222-2222-222222222222', false
    )$$,
    'an admin removes an assignment'
);
select ok(
    not exists (select 1 from public.client_assignments
                where client_id = 'c0000000-0000-0000-0000-000000000008'
                  and user_id = '22222222-2222-2222-2222-222222222222'),
    'the removed assignment is gone'
);
select lives_ok(
    $$select public.set_assignment(
        'c0000000-0000-0000-0000-000000000008', '22222222-2222-2222-2222-222222222222', false
    )$$,
    'removing twice is not an error'
);
select lives_ok(
    $$select public.set_assignment(
        'c0000000-0000-0000-0000-000000000009', '22222222-2222-2222-2222-222222222222', false
    )$$,
    'an assignment to an archived client can be removed'
);
select ok(
    not exists (select 1 from public.client_assignments
                where client_id = 'c0000000-0000-0000-0000-000000000009'),
    'the archived client has no assignments left'
);

-- A deactivated account cannot be assigned, but its assignments can be removed.
reset role;
update public.profiles set is_active = false
where id = '33333333-3333-3333-3333-333333333333';
set local role authenticated;

select throws_ok(
    $$select public.set_assignment(
        'c0000000-0000-0000-0000-000000000008', '33333333-3333-3333-3333-333333333333', true
    )$$,
    '55000',
    'user is deactivated',
    'a deactivated user cannot be assigned'
);
select lives_ok(
    $$select public.set_assignment(
        'c0000000-0000-0000-0000-000000000001', '33333333-3333-3333-3333-333333333333', false
    )$$,
    'an assignment of a deactivated user can be removed'
);
select ok(
    not exists (select 1 from public.client_assignments
                where client_id = 'c0000000-0000-0000-0000-000000000001'
                  and user_id = '33333333-3333-3333-3333-333333333333'),
    'the deactivated user is no longer assigned to Guidepost'
);

select * from finish();

rollback;
