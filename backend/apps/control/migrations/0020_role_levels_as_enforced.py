"""M15-C1: a role's stored levels read as they are enforced — acting and approving are full or none, a file is
full, masked or refused (export "view" always built the full file). Nothing anyone can do changes."""
from django.db import migrations


def forwards(apps, schema_editor):
    Role = apps.get_model("control", "StaffRole")
    for role in Role.objects.all():
        perms = dict(role.permissions or {})
        changed = False
        for cap in ("edit", "approve"):
            if perms.get(cap) not in (None, "full", "none"):
                perms[cap], changed = "none", True
        if perms.get("export") == "view":
            perms["export"], changed = "full", True
        if changed:
            role.permissions = perms
            role.save(update_fields=["permissions"])


class Migration(migrations.Migration):
    dependencies = [("control", "0019_quality_runs")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
