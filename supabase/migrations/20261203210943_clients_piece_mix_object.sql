-- A client's own piece mix is either empty (it uses the default from
-- app_settings) or a JSON object of piece type to count. The check lives in
-- the table so it holds for every writer, not only for the write functions.
alter table public.clients
    add constraint clients_piece_mix_check
    check (piece_mix is null or jsonb_typeof(piece_mix) = 'object');
