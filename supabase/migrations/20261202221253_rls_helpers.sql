-- Helper functions that answer "who is asking?" for row level security.
-- Every policy and every write function uses these three, so the rule
-- "an operator sees their assigned clients" is written once.
--
-- They live in their own schema because the API only exposes public: the
-- browser cannot call them directly, only the policies do.

create schema app;

-- Policies run with the permissions of the user who queries, so signed-in
-- users need to reach this schema. Anonymous requests never get here.
grant usage on schema app to authenticated;

-- Role of the signed-in user, or null when the account has no profile or is
-- deactivated (a deactivated user loses access at once, even with a valid
-- token). It runs with the owner's permissions because the policies on
-- profiles call it: reading profiles as the user would trigger those same
-- policies again, without end.
create function app.my_role()
returns public.user_role
language sql
stable
security definer
set search_path = ''
as $$
    select role from public.profiles where id = auth.uid() and is_active
$$;

-- True only for an active admin. A user without a role gets false, not null,
-- so tests and conditions read the same in every case.
create function app.is_admin()
returns boolean
language sql
stable
set search_path = ''
as $$
    select coalesce(app.my_role() = 'admin', false)
$$;

-- True when the signed-in user is active and assigned to the client. Admins
-- have no assignments and get false here: they see everything through
-- is_admin. It runs with the owner's permissions so it can read assignments
-- and profiles whatever their policies allow the user to see.
create function app.is_assigned(p_client_id uuid)
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
    select exists (
        select 1
        from public.client_assignments a
        join public.profiles p on p.id = a.user_id and p.is_active
        where a.user_id = auth.uid() and a.client_id = p_client_id
    )
$$;
