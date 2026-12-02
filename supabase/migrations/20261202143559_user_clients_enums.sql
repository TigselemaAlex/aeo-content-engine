-- Enum types for user roles, client status, brand asset kinds and piece types.
-- An enum column only accepts the listed values, so a typo in the app
-- (e.g. 'Admin' or 'editor') fails on insert instead of being stored.
-- Postgres sorts enum values in declaration order, not alphabetically.

create type public.user_role as enum ('admin', 'operator', 'video_reviewer');
create type public.client_status as enum ('active', 'archived');
create type public.asset_kind as enum ('logo', 'font', 'music', 'sfx', 'intro', 'outro', 'end_card_template', 'carousel_template', 'quote_template', 'broll', 'image');
create type public.piece_type as enum ('clip', 'carousel', 'post', 'blog', 'newsletter', 'quote');
