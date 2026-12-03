-- Functions and sequences start closed, like tables.
--
-- Postgres lets every role (PUBLIC) execute a new function, and Supabase also
-- grants execute and sequence use to anon in public. The API exposes every
-- function in public, so without this each write function would be callable
-- with the public key and no session. Those functions run with the owner's
-- privileges, and a missing role check would then be a write as the owner.

-- The execute privilege that PUBLIC gets comes from Postgres itself, for every
-- schema at once, so it can only be removed without "in schema".
alter default privileges for role postgres
    revoke execute on functions from public;

-- Supabase's own grant to anon in public. Signed-in users keep execute there:
-- the write functions are called with the user's session.
alter default privileges for role postgres in schema public
    revoke execute on functions from anon;

-- Nothing in the browser inserts rows, so nobody needs to advance a sequence.
alter default privileges for role postgres in schema public
    revoke all on sequences from anon, authenticated;

-- The permission helpers were created before the rule above: only signed-in
-- users run them, through the policies.
revoke execute on all functions in schema app from public;
grant execute on all functions in schema app to authenticated;

-- The trigger function that keeps versions immutable is never called directly.
-- A trigger fires whatever the privileges of the user who writes.
revoke execute on function public.prevent_version_change() from public, anon, authenticated;
