-- Agency baseline rules, clients and client profile versions.
-- A profile version holds the client's voice and Edit Spec; the baseline holds
-- the agency rules every client starts from. Both are versioned: each change
-- inserts a new row, and clients.current_profile_version_id points to the one
-- in use.

create table public.baseline_spec_versions (
    id uuid primary key default gen_random_uuid(),
    version integer not null unique check (version >= 1),
    spec jsonb not null,
    change_note text not null,
    created_by uuid not null references public.profiles (id),
    created_at timestamptz not null default now()
);

-- An archived client always has its archive date, and an active one never has.
create table public.clients (
    id uuid primary key default gen_random_uuid(),
    name text not null,
    status public.client_status not null default 'active',
    output_language text not null default 'en-US',
    post_platforms text[] not null default '{}'
        check (post_platforms <@ array['linkedin', 'facebook', 'x']),
    blog_platform text check (blog_platform in ('shopify', 'wordpress')),
    piece_mix jsonb,
    cost_cap_per_video_usd numeric(10, 2) check (cost_cap_per_video_usd > 0),
    video_review_enabled boolean not null default false,
    broll_enabled boolean not null default false,
    current_profile_version_id uuid,
    archived_at timestamptz,
    created_at timestamptz not null default now(),
    check ((status = 'archived') = (archived_at is not null))
);

-- source_import_id and source_rule_id get their foreign keys when the import
-- and rule proposal tables exist; until then nothing writes them.
-- unique (client_id, id) lets clients check that its current version belongs
-- to the same client (see the foreign key below).
create table public.client_profile_versions (
    id uuid primary key default gen_random_uuid(),
    client_id uuid not null references public.clients (id),
    version integer not null check (version >= 1),
    voice jsonb not null,
    edit_spec jsonb not null,
    change_note text not null,
    source text not null check (source in ('form', 'import', 'rule', 'rollback')),
    source_import_id uuid,
    source_rule_id uuid,
    created_by uuid not null references public.profiles (id),
    created_at timestamptz not null default now(),
    unique (client_id, version),
    unique (client_id, id)
);

-- clients and client_profile_versions point to each other, so one of the two
-- keys can only be added once both tables exist. The key compares the client
-- and the version together: a client can only point to one of its own
-- versions, never to another client's. A new client starts with no profile
-- version (null) until the admin saves the first one.
alter table public.clients
    add constraint clients_current_profile_version_fkey
    foreign key (id, current_profile_version_id)
    references public.client_profile_versions (client_id, id);

-- Versions are never edited or deleted: every job freezes the versions it used,
-- so changing one would make past pieces impossible to reproduce. These
-- triggers block update, delete and truncate (emptying the whole table, which
-- skips row triggers) for every connection, including the worker, the seed and
-- Studio, which bypass row level security.
create function public.prevent_version_change()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
    raise exception '% rows are immutable: insert a new version instead', tg_table_name;
end;
$$;

create trigger baseline_spec_versions_immutable
before update or delete on public.baseline_spec_versions
for each row execute function public.prevent_version_change();

create trigger baseline_spec_versions_no_truncate
before truncate on public.baseline_spec_versions
for each statement execute function public.prevent_version_change();

create trigger client_profile_versions_immutable
before update or delete on public.client_profile_versions
for each row execute function public.prevent_version_change();

create trigger client_profile_versions_no_truncate
before truncate on public.client_profile_versions
for each statement execute function public.prevent_version_change();
