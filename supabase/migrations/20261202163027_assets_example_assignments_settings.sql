-- Brand assets, approved examples, client assignments and global settings.
-- They come after clients and the baseline versions because they point to them.

-- Files (logo, fonts, templates...) live in object storage; this table keeps
-- their key and metadata. A new logo is a new row, so an old profile version
-- still points to the file it used. Only archived_at should change.
create table public.brand_assets (
    id uuid primary key default gen_random_uuid(),
    client_id uuid not null references public.clients (id),
    kind public.asset_kind not null,
    name text not null,
    storage_key text not null unique,
    mime_type text not null,
    size_bytes bigint not null check (size_bytes > 0),
    metadata jsonb not null default '{}',
    archived_at timestamptz,
    created_at timestamptz not null default now()
);

-- Pieces the admin marks as good examples for Claude to imitate. An example is
-- either a piece version from the history or external content pasted by the
-- admin, never both. A JSON null counts as empty, so an external example always
-- has content. piece_version_id has no foreign key yet: piece_versions does not
-- exist; the migration that creates it adds the key.
create table public.profile_examples (
    id uuid primary key default gen_random_uuid(),
    client_id uuid not null references public.clients (id),
    piece_type public.piece_type not null,
    piece_version_id uuid,
    external_content jsonb,
    note text not null,
    created_by uuid not null references public.profiles (id),
    removed_at timestamptz,
    created_at timestamptz not null default now(),
    check (num_nonnulls(piece_version_id, nullif(external_content, 'null'::jsonb)) = 1)
);

-- Which clients each operator and video reviewer can see. Admins see every
-- client and need no rows here. Only operators and video reviewers can be
-- assigned; a check cannot read profiles.role, so the function that saves
-- assignments enforces it.
create table public.client_assignments (
    client_id uuid not null references public.clients (id),
    user_id uuid not null references public.profiles (id),
    created_by uuid not null references public.profiles (id),
    created_at timestamptz not null default now(),
    primary key (client_id, user_id)
);

-- The primary key already finds the users of a client. This index finds the
-- clients of a user, which the row level security policies ask on every read.
create index client_assignments_user_id_idx on public.client_assignments (user_id);

-- Global defaults, in a single row (id is always 1). The row is created here so
-- it exists in every database; current_baseline_version_id stays empty until
-- the first baseline version is saved.
create table public.app_settings (
    id integer primary key default 1 check (id = 1),
    default_piece_mix jsonb not null
        default '{"clip": 6, "carousel": 4, "post": 6, "blog": 1, "newsletter": 1, "quote": 2}',
    default_cost_cap_per_video_usd numeric(10, 2) not null default 5
        check (default_cost_cap_per_video_usd > 0),
    source_retention_days integer not null default 90 check (source_retention_days > 0),
    share_link_days integer not null default 30 check (share_link_days > 0),
    current_baseline_version_id uuid references public.baseline_spec_versions (id),
    updated_by uuid references public.profiles (id),
    updated_at timestamptz not null default now()
);

insert into public.app_settings default values;
