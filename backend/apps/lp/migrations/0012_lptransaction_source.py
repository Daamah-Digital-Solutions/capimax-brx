from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("lp", "0011_listing_units_at_sale")]

    operations = [
        migrations.AddField(
            model_name="lptransaction", name="source_type",
            field=models.CharField(blank=True, db_index=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="lptransaction", name="source_id",
            field=models.CharField(blank=True, db_index=True, default="", max_length=64),
        ),
    ]
