-- Disposable local CI cluster only. Do not execute on any application DB.
-- createdb hdvia_purge_qa
-- psql -X -v ON_ERROR_STOP=1 -d hdvia_purge_qa -f qa/check_journey_self_deletion.sql
-- Use a fresh cluster for each major version. No real users or credentials.
\set ON_ERROR_STOP on
DO $guard$
BEGIN
    IF current_database() <> 'hdvia_purge_qa'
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
CREATE TABLE public.users (id bigint PRIMARY KEY, status text NOT NULL);
CREATE TABLE public.account_tombstones (
    user_id integer NOT NULL, deleted_by integer, deletion_type text NOT NULL,
    permanent_ban integer NOT NULL DEFAULT 0
);
CREATE TABLE public.journeys (
    id bigint PRIMARY KEY, user_id integer NOT NULL REFERENCES public.users
);
CREATE TABLE public.journey_feedback (
    id bigint PRIMARY KEY, user_id integer NOT NULL REFERENCES public.users,
    journey_id integer REFERENCES public.journeys
);
CREATE TABLE public.audit_logs (
    actor_id integer, action text NOT NULL, target_type text, target_id integer,
    detail text, ip text
);
GRANT SELECT, INSERT, UPDATE ON public.users TO hdvia_runtime;
GRANT SELECT, INSERT ON public.account_tombstones, public.journeys, public.audit_logs TO hdvia_runtime;
GRANT INSERT ON public.journey_feedback TO hdvia_runtime;
INSERT INTO public.users SELECT i, CASE WHEN i=4 THEN 'DELETED' ELSE 'ACTIVE' END
    FROM generate_series(1,10) AS i;
INSERT INTO public.journeys SELECT i, i FROM generate_series(1,10) AS i;
INSERT INTO public.journeys VALUES (11,1);
INSERT INTO public.journey_feedback SELECT i, i, i FROM generate_series(1,10) AS i;
INSERT INTO public.journey_feedback VALUES (11,1,NULL), (12,2,9);
INSERT INTO public.account_tombstones VALUES (3,3,'SELF_DELETED',0),(4,4,'SELF_DELETED',0);
INSERT INTO public.audit_logs VALUES
    (1,'JOURNEY_ANALYZED','JOURNEY',1,'itinerary','test'),
    (1,'CHAT_MESSAGE','CONVERSATION',1,'message','test'),
    (1,'LOGIN','ACCOUNT',1,'keep','test'),
    (1,'OTHER','CONVERSATION',1,'keep','test'),
    (2,'JOURNEY_FEEDBACK','JOURNEY',2,'keep','test');
\ir ../migrations/optional/journey_self_deletion.sql
\ir ../migrations/optional/journey_self_deletion.sql
DO $rights$
BEGIN
    IF (SELECT count(*) FROM public.journeys) <> 11
       OR (SELECT count(*) FROM public.journey_feedback) <> 12
       OR has_function_privilege('hdvia_runtime','public.hdvia_purge_self_deleted_journeys()','EXECUTE')
       OR has_table_privilege('hdvia_runtime','public.journeys','DELETE')
       OR has_table_privilege('hdvia_runtime','public.journey_feedback','DELETE')
       OR has_table_privilege('hdvia_runtime','public.audit_logs','UPDATE')
       OR NOT EXISTS (SELECT 1 FROM pg_trigger t JOIN pg_proc p ON p.oid=t.tgfoid
            WHERE t.tgrelid='public.users'::regclass AND t.tgname='hdvia_purge_self_deleted_journeys'
              AND t.tgenabled='O' AND p.prosecdef AND p.proconfig=ARRAY['search_path=pg_catalog']) THEN
        RAISE EXCEPTION 'Migration idempotence or ACL check failed';
    END IF;
END
$rights$;
SET ROLE hdvia_runtime;
-- A legacy controller creates a fully qualifying marker without opting in.
-- Run this before any set_config to exercise an absent setting (NULL).
BEGIN;
INSERT INTO public.account_tombstones VALUES (1,1,'SELF_DELETED',0);
UPDATE public.users SET status='DELETED' WHERE id=1;
SET LOCAL ROLE hdvia_purge_owner;
DO $legacy$
BEGIN
    IF (SELECT count(*) FROM public.journeys WHERE user_id=1) <> 2
       OR (SELECT count(*) FROM public.journey_feedback WHERE user_id=1) <> 2
       OR (SELECT count(*) FROM public.audit_logs WHERE actor_id=1 AND detail<>'') <> 4 THEN
        RAISE EXCEPTION 'An unflagged legacy operation changed journey data';
    END IF;
END
$legacy$;
ROLLBACK;
BEGIN;
SELECT pg_catalog.set_config('hdvia.purge_self_journeys', 'unknown', true);
INSERT INTO public.account_tombstones VALUES (1,1,'SELF_DELETED',0);
UPDATE public.users SET status='DELETED' WHERE id=1;
DO $unsupported$
BEGIN
    IF (SELECT count(*) FROM public.journeys WHERE user_id=1) <> 2 THEN
        RAISE EXCEPTION 'Unknown version enabled journey deletion';
    END IF;
END
$unsupported$;
ROLLBACK;
BEGIN;
SELECT pg_catalog.set_config('hdvia.purge_self_journeys', 'v1', true);
INSERT INTO public.account_tombstones VALUES (1,1,'SELF_DELETED',0);
UPDATE public.users SET status='DELETED' WHERE id=1;
ROLLBACK;
BEGIN;
SELECT pg_catalog.set_config('hdvia.purge_self_journeys', 'v1', true);
INSERT INTO public.account_tombstones VALUES
    (1,1,'SELF_DELETED',0), (2,1,'ADMIN_DELETED',0),
    (4,4,'SELF_DELETED',0), (5,1,'SELF_DELETED',0),
    (6,6,'SELF_DELETED',1), (7,7,'SELF_DELETED',0),
    (7,7,'ADMIN_DELETED',0), (8,8,'SELF_DELETED',0);
UPDATE public.users SET status='DELETED' WHERE id IN (1,2,3,4,5,6,7,10);
UPDATE public.users SET status='SUSPENDED' WHERE id=8;
COMMIT;
SET ROLE hdvia_purge_owner;
DO $check$
BEGIN
    IF (SELECT array_agg(id ORDER BY id) FROM public.journeys)
           IS DISTINCT FROM ARRAY[2,3,4,5,6,7,8,9,10]::bigint[]
       OR (SELECT array_agg(id ORDER BY id) FROM public.journey_feedback)
           IS DISTINCT FROM ARRAY[2,3,4,5,6,7,8,9,10,12]::bigint[]
       OR (SELECT count(*) FROM public.account_tombstones WHERE user_id=1) <> 1
       OR (SELECT count(*) FROM public.audit_logs) <> 5
       OR (SELECT count(*) FROM public.audit_logs WHERE actor_id=1 AND detail=''
             AND ip='' AND target_id IS NULL AND action IN ('JOURNEY_ANALYZED','CHAT_MESSAGE')) <> 2
       OR (SELECT count(*) FROM public.audit_logs WHERE detail='keep'
             AND ip='test' AND target_id=actor_id) <> 3 THEN
        RAISE EXCEPTION 'Owner boundary, transaction or audit retention failed';
    END IF;
END
$check$;
-- Cross-owner corruption must abort the update and leave both owners intact.
SET ROLE hdvia_runtime;
BEGIN;
DO $setting$
BEGIN
    IF current_setting('hdvia.purge_self_journeys', true) = 'v1' THEN
        RAISE EXCEPTION 'Purge setting leaked from the previous transaction';
    END IF;
END
$setting$;
SELECT pg_catalog.set_config('hdvia.purge_self_journeys', 'v1', true);
INSERT INTO public.account_tombstones VALUES (9,9,'SELF_DELETED',0);
DO $conflict$
BEGIN
    BEGIN
        UPDATE public.users SET status='DELETED' WHERE id=9;
        RAISE EXCEPTION 'Expected a foreign key error';
    EXCEPTION WHEN foreign_key_violation THEN
        NULL;
    END;
END
$conflict$;
ROLLBACK;
SET ROLE hdvia_purge_owner;
\ir ../migrations/optional/journey_self_deletion_rollback.sql
\ir ../migrations/optional/journey_self_deletion_rollback.sql
DO $end$
BEGIN
    IF to_regprocedure('public.hdvia_purge_self_deleted_journeys()') IS NOT NULL
       OR EXISTS (SELECT 1 FROM pg_trigger WHERE tgname='hdvia_purge_self_deleted_journeys')
       OR (SELECT count(*) FROM public.journeys) <> 9
       OR (SELECT count(*) FROM public.journey_feedback) <> 10
       OR NOT EXISTS (SELECT 1 FROM public.users WHERE id=9 AND status='ACTIVE') THEN
        RAISE EXCEPTION 'Rollback or atomicity check failed';
    END IF;
END
$end$;
RESET ROLE;
SELECT 'PASS journey self deletion' AS verdict;
