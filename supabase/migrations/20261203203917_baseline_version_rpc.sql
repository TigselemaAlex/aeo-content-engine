-- Saves a new version of the agency baseline rules and makes it the current
-- one. The single app_settings row is locked first, so two admins saving at
-- the same time take turns and get consecutive version numbers instead of
-- colliding on the same one.
create function public.save_baseline_version(p_spec jsonb, p_note text)
returns uuid
language plpgsql
security definer
set search_path = ''
as $$
declare
    v_version integer;
    v_id uuid;
begin
    if not app.is_admin() then
        raise exception 'only admins can save baseline versions' using errcode = '42501';
    end if;

    if jsonb_typeof(p_spec) is distinct from 'object' then
        raise exception 'spec must be a valid json object' using errcode = '22023';
    end if;

    if coalesce(trim(p_note), '') = '' then
        raise exception 'change note is required' using errcode = '22023';
    end if;

    perform 1 from public.app_settings where id = 1 for update;
    if not found then
        raise exception 'app settings row is missing' using errcode = 'P0002';
    end if;

    select coalesce(max(version), 0) + 1 into v_version from public.baseline_spec_versions;

    insert into public.baseline_spec_versions (version, spec, change_note, created_by)
    values (v_version, p_spec, p_note, auth.uid())
    returning id into v_id;

    update public.app_settings set
        current_baseline_version_id = v_id,
        updated_by = auth.uid(),
        updated_at = now()
    where id = 1;

    return v_id;
end;
$$;
