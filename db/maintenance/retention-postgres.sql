-- PostgreSQL is unsupported by domain schema version 002 and these workers.
-- Do not run this obsolete retention job. No data is deleted.
SELECT 'unsupported_postgresql_domain' AS status;
