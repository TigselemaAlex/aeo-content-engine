-- Write functions for clients, admin only. Clients are archived, never
-- deleted: past jobs and pieces still point to them.

-- Creates a client when p_id is null and edits it otherwise, returning its id.
-- Every field is required, so a field the caller forgot fails instead of
-- quietly going back to its default. An archived client is not edited;
-- status and the current profile version have their own functions.
create function public.upsert_client(
    p_id uuid,
    p_name text,
    p_output_language text,
    p_post_platforms text[],
    p_blog_platform text,
    p_piece_mix jsonb,
    p_cost_cap_per_video_usd numeric,
    p_video_review_enabled boolean,
    p_broll_enabled boolean)
returns uuid
language plpgsql
security definer
set search_path = ''
as $$
declare
    v_id uuid;
    v_exists boolean;
begin
    if not app.is_admin() then
        raise exception 'only admins can save clients' using errcode = '42501';
    end if;

    if coalesce(trim(p_name), '') = '' then
        raise exception 'name is required' using errcode = '22023';
    end if;

    if p_id is null then
        insert into public.clients
            (
                name,
                output_language,
                post_platforms,
                blog_platform,
                piece_mix,
                cost_cap_per_video_usd,
                video_review_enabled,
                broll_enabled
            ) values
            (
                trim(p_name),
                p_output_language,
                p_post_platforms,
                p_blog_platform,
                p_piece_mix,
                p_cost_cap_per_video_usd,
                p_video_review_enabled,
                p_broll_enabled
            )
        returning id into v_id;
        return v_id;
    else
        update public.clients set
            name = trim(p_name),
            output_language = p_output_language,
            post_platforms = p_post_platforms,
            blog_platform = p_blog_platform,
            piece_mix = p_piece_mix,
            cost_cap_per_video_usd = p_cost_cap_per_video_usd,
            video_review_enabled = p_video_review_enabled,
            broll_enabled = p_broll_enabled
        where id = p_id and status = 'active' returning id into v_id;
        if not found then
            select exists(select 1 from public.clients where id = p_id) into v_exists;
            if v_exists then
                raise exception 'client is archived' using errcode = '55000';
            else
                raise exception 'client not found' using errcode = 'P0002';
            end if;
        end if;
        return v_id;
    end if;
end;
$$;

-- The update only happens from the expected status, so archiving twice is an
-- error the screen can show instead of a silent success.
create function public.archive_client(p_id uuid)
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
    v_exists boolean;
begin
    if not app.is_admin() then
        raise exception 'only admins can archive clients' using errcode = '42501';
    end if;

    update public.clients set
        status = 'archived',
        archived_at = now()
    where id = p_id and status = 'active';
    if not found then
        select exists(select 1 from public.clients where id = p_id) into v_exists;
        if v_exists then
            raise exception 'client is already archived' using errcode = '55000';
        else
            raise exception 'client not found' using errcode = 'P0002';
        end if;
    end if;
end;
$$;

-- Brings an archived client back, so archiving by mistake never needs a
-- manual fix in the database.
create function public.restore_client(p_id uuid)
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
    v_exists boolean;
begin
    if not app.is_admin() then
        raise exception 'only admins can restore clients' using errcode = '42501';
    end if;

    update public.clients set
        status = 'active',
        archived_at = null
    where id = p_id and status = 'archived';
    if not found then
        select exists(select 1 from public.clients where id = p_id) into v_exists;
        if v_exists then
            raise exception 'client is already active' using errcode = '55000';
        else
            raise exception 'client not found' using errcode = 'P0002';
        end if;
    end if;
end;
$$;
