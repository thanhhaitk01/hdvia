-- Isolated PostgreSQL 16+ only. Fresh empty cluster, never on a service.
-- psql -X -v ON_ERROR_STOP=1 -d hdvia_purge_qa -f qa/check_self_account_ip.sql
\set ON_ERROR_STOP on
DO $guard$
BEGIN
    IF current_database()<>'hdvia_purge_qa'
       OR EXISTS (SELECT 1 FROM pg_roles WHERE rolname IN ('hdvia_runtime','hdvia_purge_owner'))
       OR EXISTS (SELECT 1 FROM pg_class WHERE relnamespace='public'::regnamespace) THEN
        RAISE EXCEPTION 'Disposable empty fixture database and fresh cluster required';
    END IF;
END
$guard$;
CREATE ROLE hdvia_purge_owner NOLOGIN;
CREATE ROLE hdvia_runtime NOLOGIN NOINHERIT;
GRANT USAGE, CREATE ON SCHEMA public TO hdvia_purge_owner;
GRANT USAGE ON SCHEMA public TO hdvia_runtime;
SET ROLE hdvia_purge_owner;
CREATE TABLE public.users(id bigint PRIMARY KEY, status text NOT NULL,role text NOT NULL);
CREATE TABLE public.account_tombstones(user_id integer,deleted_by integer,deletion_type text,
    permanent_ban integer,original_profile_json text);
CREATE TABLE public.journeys(id bigint PRIMARY KEY,user_id integer REFERENCES users(id));
CREATE TABLE public.journey_feedback(user_id integer,journey_id integer REFERENCES journeys(id));
CREATE TABLE public.audit_logs(actor_id integer,action text,target_type text,target_id integer,
    detail text,ip text,created_at text);
CREATE TABLE public.auth_attempts(identity text,ip text);
GRANT SELECT, INSERT, UPDATE ON public.users TO hdvia_runtime;
GRANT SELECT, INSERT ON public.account_tombstones, public.journeys, public.audit_logs TO hdvia_runtime;
INSERT INTO users SELECT i, CASE WHEN i=4 THEN 'DELETED' ELSE 'ACTIVE' END,
    CASE WHEN i=5 THEN 'ADMIN' ELSE 'USER' END FROM generate_series(1,8) i;
INSERT INTO journeys SELECT i,i FROM generate_series(1,8) i;
INSERT INTO audit_logs SELECT i,'LOGIN',NULL,NULL,'','old','time' FROM generate_series(1,8) i;
INSERT INTO auth_attempts VALUES ('synthetic','keep');
INSERT INTO account_tombstones VALUES (4,4,'SELF_DELETED',0,'{}');
\ir ../migrations/optional/journey_self_deletion.sql
\ir ../migrations/optional/self_account_ip.sql
\ir ../migrations/optional/self_account_ip.sql
DO $rights$
BEGIN
    IF (SELECT count(*) FROM audit_logs WHERE ip='old')<>8
       OR has_table_privilege('hdvia_runtime','public.audit_logs','UPDATE')
       OR has_function_privilege('hdvia_runtime','public.hdvia_remove_self_account_ip()','EXECUTE')
       OR has_function_privilege('hdvia_runtime','public.hdvia_omit_late_account_ip()','EXECUTE') THEN
        RAISE EXCEPTION 'Unexpected grants or history mutation';
    END IF;
END
$rights$;
SET ROLE hdvia_runtime;
INSERT INTO audit_logs VALUES (1,'POLICIES_ACCEPTED','USER',1,'v-test','old','time'),
    (1,'USER_REGISTERED_LOCAL','USER',1,'EMAIL','old','time'),
    (1,'USER_REGISTERED_SOCIAL','USER',1,'provider','old','time'),
    (1,'LOGIN_SOCIAL','USER',1,'provider','old','time'),
    (1,'LOGOUT',NULL,NULL,'','old','time'), (1,'ROLE_CHANGE','USER',1,'admin','keep','time');
BEGIN;
SELECT set_config('hdvia.purge_self_journeys','v1',true);
INSERT INTO account_tombstones VALUES (2,2,'SELF_DELETED',0,'{}');
UPDATE users SET status='DELETED' WHERE id=2;
COMMIT;
BEGIN;
SELECT set_config('hdvia.purge_self_journeys','v1',true);
SELECT set_config('hdvia.remove_self_account_ip','v1',true);
INSERT INTO account_tombstones VALUES (1,1,'SELF_DELETED',0,'{"account_audit_ip":"omit-v1"}');
UPDATE users SET status='DELETED' WHERE id=1;
ROLLBACK;
BEGIN;
SELECT set_config('hdvia.purge_self_journeys','v1',true);
SELECT set_config('hdvia.remove_self_account_ip','v1',true);
INSERT INTO account_tombstones VALUES (3,8,'ADMIN_DELETED',0,'{}');
DO $bad$
BEGIN
    BEGIN
        UPDATE users SET status='DELETED' WHERE id=3;
    EXCEPTION WHEN raise_exception THEN
        IF SQLERRM='Missing unique self-deletion marker' THEN RETURN; END IF;
        RAISE;
    END;
    RAISE EXCEPTION 'Missing self marker accepted';
END
$bad$;
ROLLBACK;
BEGIN;
SELECT set_config('hdvia.purge_self_journeys','v1',true);
SELECT set_config('hdvia.remove_self_account_ip','v1',true);
INSERT INTO account_tombstones VALUES (1,1,'SELF_DELETED',0,'{"account_audit_ip":"omit-v1"}'),
    (5,5,'SELF_DELETED',0,'{}');
UPDATE users SET status='DELETED' WHERE id IN (1,5);
COMMIT;
INSERT INTO audit_logs SELECT i,'LOGOUT',NULL,NULL,'','late','time' FROM generate_series(1,5) i;
SET ROLE hdvia_purge_owner;
DO $assert$
BEGIN
    IF current_setting('hdvia.remove_self_account_ip',true)='v1'
       OR (SELECT count(*) FROM audit_logs WHERE ip='' AND actor_id=1)<>7
       OR NOT EXISTS (SELECT 1 FROM audit_logs WHERE actor_id=1 AND action='POLICIES_ACCEPTED'
            AND ip='' AND detail='v-test' AND target_id=1 AND created_at='time')
       OR NOT EXISTS (SELECT 1 FROM audit_logs WHERE actor_id=1 AND action='ROLE_CHANGE' AND ip='keep')
       OR (SELECT count(*) FROM audit_logs WHERE ip='late')<>4
       OR (SELECT count(*) FROM audit_logs WHERE ip='old')<>7
       OR (SELECT count(*) FROM auth_attempts WHERE ip='keep')<>1
       OR (SELECT array_agg(id ORDER BY id) FROM journeys) IS DISTINCT FROM ARRAY[3,4,6,7,8]::bigint[] THEN
        RAISE EXCEPTION 'Unexpected self-delete, audit or rollback behavior';
    END IF;
END
$assert$;
\ir ../migrations/optional/self_account_ip_rollback.sql
\ir ../migrations/optional/self_account_ip_rollback.sql
SET ROLE hdvia_runtime;
BEGIN;
SELECT set_config('hdvia.purge_self_journeys','v1',true);
INSERT INTO account_tombstones VALUES (6,6,'SELF_DELETED',0,'{}');
UPDATE users SET status='DELETED' WHERE id=6;
COMMIT;
DO $compat$
BEGIN
    IF EXISTS (SELECT 1 FROM journeys WHERE user_id=6)
       OR NOT EXISTS (SELECT 1 FROM audit_logs WHERE ip='old' AND actor_id=6)
       OR to_regprocedure('public.hdvia_remove_self_account_ip()') IS NOT NULL
       OR to_regprocedure('public.hdvia_omit_late_account_ip()') IS NOT NULL THEN
        RAISE EXCEPTION 'Original v1 policy not preserved by rollback';
    END IF;
END
$compat$;
RESET ROLE;
SELECT 'PASS scoped account audit IP' AS verdict;
