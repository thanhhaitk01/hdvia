-- Roll back the app or suspend self-deletion first. Removing this trigger
-- does not reconstruct any history already erased on an owner's request.
BEGIN;
SET LOCAL search_path = pg_catalog;
SET LOCAL lock_timeout = '5s';
LOCK TABLE public.users IN SHARE ROW EXCLUSIVE MODE;
DO $check$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_trigger
        WHERE tgrelid='public.users'::regclass AND tgname='hdvia_purge_self_deleted_journeys'
          AND tgfoid IS DISTINCT FROM to_regprocedure('public.hdvia_purge_self_deleted_journeys()')
    ) THEN
        RAISE EXCEPTION 'Unexpected trigger definition';
    END IF;
END
$check$;
DROP TRIGGER IF EXISTS hdvia_purge_self_deleted_journeys ON public.users;
DROP FUNCTION IF EXISTS public.hdvia_purge_self_deleted_journeys() RESTRICT;
COMMIT;
