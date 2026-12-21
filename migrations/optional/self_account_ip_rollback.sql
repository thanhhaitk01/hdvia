-- Disable HDVIA_SELF_DELETE_ACCOUNT_IP first. Returning to journey v1
-- cannot restore old IPs and removes the late-event guard for future writes.
BEGIN;
SET LOCAL search_path = pg_catalog;
SET LOCAL lock_timeout = '5s';
LOCK TABLE public.users, public.audit_logs IN SHARE ROW EXCLUSIVE MODE;
DO $guard$
BEGIN
    IF current_user='hdvia_runtime' OR EXISTS (
        SELECT 1 FROM pg_class WHERE oid IN (
            'public.users'::regclass,'public.audit_logs'::regclass
        ) AND relowner<>current_user::regrole
    ) OR EXISTS (
        SELECT 1 FROM pg_trigger WHERE (tgrelid, tgname) IN (
            ('public.users'::regclass,'hdvia_remove_self_account_ip'),
            ('public.audit_logs'::regclass,'hdvia_omit_late_account_ip')
        ) AND tgfoid IS DISTINCT FROM to_regprocedure('public.' || tgname || '()')
    ) THEN
        RAISE EXCEPTION 'Unexpected owner or trigger';
    END IF;
END
$guard$;
DROP TRIGGER IF EXISTS hdvia_omit_late_account_ip ON public.audit_logs;
DROP TRIGGER IF EXISTS hdvia_remove_self_account_ip ON public.users;
DROP FUNCTION IF EXISTS public.hdvia_omit_late_account_ip() RESTRICT;
DROP FUNCTION IF EXISTS public.hdvia_remove_self_account_ip() RESTRICT;
COMMIT;
