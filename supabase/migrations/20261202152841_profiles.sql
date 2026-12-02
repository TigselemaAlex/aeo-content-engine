-- One row per Supabase Auth account, with the same id: the app's own data
-- about each user (name, role, active flag). auth.users belongs to Supabase,
-- so nothing of ours is stored there.
-- Users are deactivated (is_active = false), never deleted: their jobs,
-- corrections and approvals keep pointing to them. That is why the foreign
-- key to auth.users has no "on delete" action: Postgres refuses to delete
-- an account that still has a profile.

create table public.profiles (
    id uuid primary key references auth.users(id),
    email text not null,
    full_name text not null,
    role public.user_role not null,
    is_active boolean not null default true,
    created_by uuid references public.profiles(id),
    created_at timestamptz not null default now()
);
