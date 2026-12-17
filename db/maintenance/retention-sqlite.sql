-- Retention is deliberately disabled after migration 002.
-- audit_log, task_commands and task_outbox are append-only. Deleting commands
-- breaks retry safety; deleting outbox rows breaks replay. Define an explicit
-- archival/watermark contract before adding an operator-approved retention job.
SELECT 'retention_disabled_append_only_domain' AS status;
