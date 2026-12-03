-- Write functions for client profile versions, admin only. A version is never
-- edited: every save, including going back to an older one, adds the next
-- version and makes it the client's current one.

-- Shared by the two functions below. Locking the client row makes two saves
-- for the same client take turns, so they get consecutive numbers instead of
-- colliding on the same one. It runs with the privileges of the function that
-- calls it, so called on its own it can write nothing.
create function app.insert_profile_version(
    p_client_id uuid,
    p_voice jsonb,
    p_edit_spec jsonb,
    p_note text,
    p_source text
)
returns uuid
language plpgsql
set search_path = ''
as $$
declare
    v_status public.client_status;
    v_version integer;
    v_id uuid;
begin
    select status into v_status from public.clients where id = p_client_id for update;
    if not found then
        raise exception 'client not found' using errcode = 'P0002';
    end if;

    if v_status = 'archived' then
        raise exception 'client is archived' using errcode = '55000';
    end if;

    select coalesce(max(version), 0) + 1 into v_version from public.client_profile_versions where client_id = p_client_id;

    insert into public.client_profile_versions (
        client_id,
        version,
        voice,
        edit_spec,
        change_note,
        source,
        created_by
    ) values (
        p_client_id,
        v_version,
        p_voice,
        p_edit_spec,
        p_note,
        p_source,
        auth.uid()
    ) returning id into v_id;

    update public.clients set current_profile_version_id = v_id where id = p_client_id;

    return v_id;
end;
$$;

-- Saves the voice and Edit Spec from the form. Only their shape is checked
-- here (both JSON objects); their content is validated by the app before it
-- calls.
create function public.save_profile_version(
    p_client_id uuid,
    p_voice jsonb,
    p_edit_spec jsonb,
    p_note text
)
returns uuid
language plpgsql
security definer
set search_path = ''
as $$
begin
    if not app.is_admin() then
        raise exception 'only admins can save profile versions' using errcode = '42501';
    end if;

    if jsonb_typeof(p_voice) is distinct from 'object' then
        raise exception 'voice must be a valid json object' using errcode = '22023';
    end if;

    if jsonb_typeof(p_edit_spec) is distinct from 'object' then
        raise exception 'edit spec must be a valid json object' using errcode = '22023';
    end if;

    if coalesce(trim(p_note), '') = '' then
        raise exception 'change note is required' using errcode = '22023';
    end if;

    return app.insert_profile_version(p_client_id, p_voice, p_edit_spec, p_note, 'form');
end;
$$;

-- Goes back to an older version by copying it into a new one, so the history
-- is never lost. The database copies the content itself, so the browser cannot
-- change it on the way. A version with the same voice and Edit Spec as the
-- current one is refused: going back to it would only add an identical copy.
create function public.rollback_profile_version(p_version_id uuid, p_note text)
returns uuid
language plpgsql
security definer
set search_path = ''
as $$
declare
    v_client_id uuid;
    v_voice jsonb;
    v_edit_spec jsonb;
begin
    if not app.is_admin() then
        raise exception 'only admins can roll back profile versions' using errcode = '42501';
    end if;

    if coalesce(trim(p_note), '') = '' then
        raise exception 'change note is required' using errcode = '22023';
    end if;

    select client_id, voice, edit_spec into v_client_id, v_voice, v_edit_spec
    from public.client_profile_versions where id = p_version_id;
    if not found then
        raise exception 'profile version not found' using errcode = 'P0002';
    end if;

    if exists (
        select 1
        from public.clients c
        join public.client_profile_versions cur on cur.id = c.current_profile_version_id
        where c.id = v_client_id and cur.voice = v_voice and cur.edit_spec = v_edit_spec
    ) then
        raise exception 'version matches the current one' using errcode = '55000';
    end if;

    return app.insert_profile_version(v_client_id, v_voice, v_edit_spec, p_note, 'rollback');
end;
$$;
