-- Assigns an operator or video reviewer to a client, or removes the
-- assignment. Repeating either action is harmless, so the screen can send the
-- state it wants without first reading the current one. Removing never checks
-- anything else, so an assignment can always be cleaned up, even for an
-- archived client or a deactivated account.
create function public.set_assignment(p_client_id uuid, p_user_id uuid, p_assigned boolean)
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
    v_client_status public.client_status;
    v_role public.user_role;
    v_is_active boolean;
begin
    if not app.is_admin() then
        raise exception 'only admins can change assignments' using errcode = '42501';
    end if;

    if p_assigned is null then
        raise exception 'assigned must be true or false' using errcode = '22023';
    end if;

    if not p_assigned then
        delete from public.client_assignments
        where client_id = p_client_id and user_id = p_user_id;
        return;
    end if;

    select status into v_client_status from public.clients where id = p_client_id;
    if not found then
        raise exception 'client not found' using errcode = 'P0002';
    end if;
    if v_client_status = 'archived' then
        raise exception 'client is archived' using errcode = '55000';
    end if;

    select role, is_active into v_role, v_is_active from public.profiles where id = p_user_id;
    if not found then
        raise exception 'user not found' using errcode = 'P0002';
    end if;
    if not v_is_active then
        raise exception 'user is deactivated' using errcode = '55000';
    end if;
    if v_role not in ('operator', 'video_reviewer') then
        raise exception 'only operators and video reviewers can be assigned' using errcode = '22023';
    end if;

    insert into public.client_assignments (client_id, user_id, created_by)
    values (p_client_id, p_user_id, auth.uid())
    on conflict do nothing;
end;
$$;
