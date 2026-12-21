-- Optional, owner-only PostgreSQL migration. Apply in a dedicated migration
-- session before enabling self-deletion in the new app. No historical sweep.
BEGIN;
SET LOCAL search_path = pg_catalog;
SET LOCAL lock_timeout = '5s';
LOCK TABLE public.users IN SHARE ROW EXCLUSIVE MODE;

DO $preflight$
BEGIN
    IF current_user = 'hdvia_runtime'
       OR EXISTS (
           SELECT 1 FROM pg_class WHERE oid IN (
               'public.users'::regclass, 'public.journeys'::regclass,
               'public.journey_feedback'::regclass, 'public.audit_logs'::regclass,
               'public.account_tombstones'::regclass
           ) AND relowner <> current_user::regrole
       ) THEN
        RAISE EXCEPTION 'Apply as the owner of the HDVIA tables';
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_trigger
        WHERE tgrelid='public.users'::regclass AND tgname='hdvia_purge_self_deleted_journeys'
          AND tgfoid IS DISTINCT FROM to_regprocedure('public.hdvia_purge_self_deleted_journeys()')
    ) THEN
        RAISE EXCEPTION 'Existing trigger name belongs to another function';
    END IF;
END
$preflight$;

CREATE OR REPLACE FUNCTION public.hdvia_purge_self_deleted_journeys()
RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog
AS $purge$
BEGIN
    IF TG_RELID <> 'public.users'::regclass OR TG_OP <> 'UPDATE'
       OR TG_WHEN <> 'AFTER' OR TG_LEVEL <> 'ROW' OR NEW.id <> OLD.id THEN
        RAISE EXCEPTION 'Unexpected journey purge context';
    END IF;
    -- Older app versions write the same tombstone. Only the new self-service
    -- path opts in via set_config(..., true) for this transaction.
    IF current_setting('hdvia.purge_self_journeys', true) IS DISTINCT FROM 'v1' THEN
        RETURN NEW;
    END IF;
    -- The app inserts one tombstone in the same top-level transaction
    -- before changing status. A historical or admin marker never qualifies.
    IF NOT (
        SELECT count(*) = 1 AND count(*) FILTER (
            WHERE t.deletion_type = 'SELF_DELETED' AND t.deleted_by = OLD.id
              AND t.permanent_ban = 0
        ) = 1
        FROM public.account_tombstones AS t
        WHERE t.user_id = OLD.id AND t.xmin = pg_current_xact_id()::xid
    ) THEN
        RETURN NEW;
    END IF;
    -- Foreign keys intentionally abort the whole deletion on inconsistent
    -- cross-owner feedback rather than remove another user's records.
    DELETE FROM public.journey_feedback WHERE user_id = OLD.id;
    DELETE FROM public.journeys WHERE user_id = OLD.id;
    UPDATE public.audit_logs SET detail = '', ip = '', target_id = NULL
      WHERE actor_id = OLD.id AND (target_type = 'JOURNEY'
          OR (target_type = 'CONVERSATION' AND action = 'CHAT_MESSAGE'));
    RETURN NEW;
END
$purge$;

REVOKE ALL ON FUNCTION public.hdvia_purge_self_deleted_journeys() FROM PUBLIC, hdvia_runtime;
CREATE OR REPLACE TRIGGER hdvia_purge_self_deleted_journeys
AFTER UPDATE OF status ON public.users
FOR EACH ROW
WHEN (OLD.status <> 'DELETED' AND NEW.status = 'DELETED')
EXECUTE FUNCTION public.hdvia_purge_self_deleted_journeys();
ALTER TABLE public.users ENABLE TRIGGER hdvia_purge_self_deleted_journeys;
COMMIT;
