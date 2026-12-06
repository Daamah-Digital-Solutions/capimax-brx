from django.db import migrations


def seed(apps, schema_editor):
    from apps.control.permissions import seed_builtin_roles

    seed_builtin_roles(apps)


class Migration(migrations.Migration):
    dependencies = [("control", "0001_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
