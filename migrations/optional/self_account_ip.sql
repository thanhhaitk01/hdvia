-- Optional PostgreSQL 16+ extension to journey_self_deletion.sql.
-- Install as the owner only. No existing row is changed during installation.
BEGIN;
SET LOCAL search_path = pg_catalog;
SET LOCAL lock_timeout = '5s';
LOCK TABLE public.users, public.audit_logs IN SHARE ROW EXCLUSIVE MODE;
DO $guard$
BEGIN
    IF current_user = 'hdvia_runtime' OR EXISTS (
        SELECT 1 FROM pg_class WHERE oid IN (
            'public.users'::regclass, 'public.audit_logs'::regclass, 'public.account_tombstones'::regclass
        ) AND relowner<>current_user::regrole
    ) OR NOT EXISTS (
        SELECT 1 FROM pg_trigger WHERE tgrelid='public.users'::regclass AND tgenabled IN ('O','A')
        AND tgname='hdvia_purge_self_deleted_journeys'
        AND tgfoid=to_regprocedure('public.hdvia_purge_self_deleted_journeys()')
    ) THEN
        RAISE EXCEPTION 'Expected table owner and existing self-deletion trigger';
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_trigger WHERE (tgrelid, tgname) IN (
            ('public.users'::regclass,'hdvia_remove_self_account_ip'),
            ('public.audit_logs'::regclass,'hdvia_omit_late_account_ip')
        ) AND tgfoid IS DISTINCT FROM to_regprocedure('public.' || tgname || '()')
    ) THEN
        RAISE EXCEPTION 'Existing trigger points to a different function';
    END IF;
END
$guard$;

CREATE OR REPLACE FUNCTION public.hdvia_remove_self_account_ip()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $scrub$
BEGIN
    IF TG_RELID <> 'public.users'::regclass OR TG_OP <> 'UPDATE'
       OR TG_WHEN <> 'AFTER' OR TG_LEVEL <> 'ROW' OR NEW.id <> OLD.id THEN
        RAISE EXCEPTION 'Unexpected account audit trigger context';
    END IF;
    IF current_setting('hdvia.remove_self_account_ip',true) IS DISTINCT FROM 'v1'
       OR current_setting('hdvia.purge_self_journeys',true) IS DISTINCT FROM 'v1'
       OR OLD.role IN ('ADMIN','SUPER_ADMIN') OR NEW.role IN ('ADMIN','SUPER_ADMIN') THEN
        RETURN NEW;
    END IF;
    IF NOT (SELECT count(*)=1 AND count(*) FILTER (
        WHERE t.deleted_by=OLD.id AND t.deletion_type='SELF_DELETED' AND t.permanent_ban=0
        AND CASE WHEN t.original_profile_json IS JSON OBJECT
            THEN t.original_profile_json::jsonb->>'account_audit_ip' END='omit-v1')=1
        FROM public.account_tombstones t WHERE t.user_id=OLD.id
        AND t.xmin=pg_current_xact_id()::xid) THEN
        RAISE EXCEPTION 'Missing unique self-deletion marker';
    END IF;
    UPDATE public.audit_logs SET ip='' WHERE actor_id=OLD.id AND ip<>'' AND action IN (
        'USER_REGISTERED_LOCAL','USER_REGISTERED_SOCIAL','POLICIES_ACCEPTED',
        'LOGIN','LOGIN_SOCIAL','LOGOUT');
    RETURN NEW;
END
$scrub$;

-- An older client can still write a LOGOUT event after deletion. Lock the
-- same user row before checking the marker. No new permissions for web role.
CREATE OR REPLACE FUNCTION public.hdvia_omit_late_account_ip()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $late$
DECLARE
    is_deleted boolean;
BEGIN
    SELECT u.status='DELETED' AND u.role NOT IN ('ADMIN','SUPER_ADMIN') INTO is_deleted
        FROM public.users u WHERE u.id=NEW.actor_id FOR SHARE;
    IF is_deleted AND EXISTS (
        SELECT 1 FROM public.account_tombstones t
        WHERE t.user_id=NEW.actor_id AND t.deleted_by=t.user_id
            AND t.deletion_type='SELF_DELETED' AND t.permanent_ban=0
            AND CASE WHEN t.original_profile_json IS JSON OBJECT
                THEN t.original_profile_json::jsonb->>'account_audit_ip' END='omit-v1'
    ) THEN
        NEW.ip := '';
    END IF;
    RETURN NEW;
END
$late$;

REVOKE ALL ON FUNCTION public.hdvia_remove_self_account_ip() FROM PUBLIC, hdvia_runtime;
REVOKE ALL ON FUNCTION public.hdvia_omit_late_account_ip() FROM PUBLIC, hdvia_runtime;
CREATE OR REPLACE TRIGGER hdvia_remove_self_account_ip
AFTER UPDATE OF status ON public.users FOR EACH ROW
WHEN (OLD.status <> 'DELETED' AND NEW.status = 'DELETED')
EXECUTE FUNCTION public.hdvia_remove_self_account_ip();
CREATE OR REPLACE TRIGGER hdvia_omit_late_account_ip
BEFORE INSERT ON public.audit_logs FOR EACH ROW
WHEN (NEW.actor_id IS NOT NULL AND NEW.ip<>'' AND NEW.action IN (
    'USER_REGISTERED_LOCAL','USER_REGISTERED_SOCIAL','POLICIES_ACCEPTED',
    'LOGIN','LOGIN_SOCIAL','LOGOUT'))
EXECUTE FUNCTION public.hdvia_omit_late_account_ip();
ALTER TABLE public.users ENABLE TRIGGER hdvia_remove_self_account_ip;
ALTER TABLE public.audit_logs ENABLE TRIGGER hdvia_omit_late_account_ip;
COMMIT;
