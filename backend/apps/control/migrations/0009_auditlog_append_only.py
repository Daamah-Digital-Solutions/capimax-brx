"""B16 — the audit log is append-only in the database itself: no UPDATE, no DELETE.

The only change allowed is Django's ON DELETE SET NULL of the actor link when that user account is
deleted, and only if nothing else in the row changes (actor_label still says who it was).
PostgreSQL only (production and tests); other databases rely on the model / queryset guard.
"""
from django.db import migrations

CREATE = r"""
CREATE OR REPLACE FUNCTION control_auditlog_append_only() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'UPDATE'
       AND NEW.actor_id IS NULL AND OLD.actor_id IS NOT NULL
       AND (to_jsonb(NEW) - 'actor_id') = (to_jsonb(OLD) - 'actor_id') THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'control_auditlog is append-only (% refused)', TG_OP;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS control_auditlog_append_only ON control_auditlog;
CREATE TRIGGER control_auditlog_append_only
    BEFORE UPDATE OR DELETE ON control_auditlog
    FOR EACH ROW EXECUTE FUNCTION control_auditlog_append_only();
"""

DROP = r"""
DROP TRIGGER IF EXISTS control_auditlog_append_only ON control_auditlog;
DROP FUNCTION IF EXISTS control_auditlog_append_only();
"""


def forward(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(CREATE, params=None)   # raw SQL: its % is PL/pgSQL, not a placeholder


def backward(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(DROP, params=None)


class Migration(migrations.Migration):
    dependencies = [("control", "0008_recon_bank_no_account")]
    operations = [migrations.RunPython(forward, backward)]
