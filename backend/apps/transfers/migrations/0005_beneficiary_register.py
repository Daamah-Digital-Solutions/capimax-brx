"""The beneficiary register as Capimax PropShare's: role, identity document, coverage, condition,
notes, copies of the identity document, and a certificate per person (numbered, versioned).

Every existing beneficiary gets a certificate number of their own; their scope starts as
Ownership Rights + Wallet Balance, which is what an approved claim gave them until now (their share
of the units and of the wallet)."""
import secrets
import uuid

import django.db.models.deletion
from django.db import migrations, models
from django.db.models import Q

import apps.core.private_media

_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _numbers(apps, schema_editor):
    Beneficiary = apps.get_model("transfers", "Beneficiary")
    EstateCertificate = apps.get_model("transfers", "EstateCertificate")
    taken = set(EstateCertificate.objects.values_list("number", flat=True))
    for b in Beneficiary.objects.all():
        while True:
            raw = "".join(secrets.choice(_ALPHABET) for _ in range(8))
            number = f"CPB-{raw[:4]}-{raw[4:]}"
            if number not in taken:
                break
        taken.add(number)
        b.certificate_no = number
        b.scope = ["ownership", "wallet"]
        b.save(update_fields=["certificate_no", "scope"])


class Migration(migrations.Migration):

    dependencies = [
        ("transfers", "0004_unittransfer_plan"),
    ]

    operations = [
        migrations.RemoveConstraint(model_name="beneficiary", name="uniq_beneficiary_email"),
        migrations.AlterField(model_name="beneficiary", name="full_name", field=models.CharField(max_length=200)),
        migrations.AlterField(
            model_name="beneficiary", name="relationship",
            field=models.CharField(blank=True, default="", max_length=80),
        ),
        migrations.AlterField(
            model_name="beneficiary", name="email", field=models.EmailField(blank=True, default="", max_length=254),
        ),
        migrations.AddField(
            model_name="beneficiary", name="role",
            field=models.CharField(
                choices=[("beneficiary", "Beneficiary"), ("heir", "Heir"), ("authorized", "Authorized Person"),
                         ("legal", "Legal Representative")],
                default="beneficiary", max_length=20,
            ),
        ),
        migrations.AddField(
            model_name="beneficiary", name="phone", field=models.CharField(blank=True, default="", max_length=40),
        ),
        migrations.AddField(
            model_name="beneficiary", name="id_type", field=models.CharField(default="Passport", max_length=40),
        ),
        migrations.AddField(
            model_name="beneficiary", name="id_number", field=models.CharField(blank=True, default="", max_length=80),
        ),
        migrations.AddField(model_name="beneficiary", name="scope", field=models.JSONField(default=list)),
        migrations.AddField(
            model_name="beneficiary", name="trigger",
            field=models.CharField(
                choices=[("death", "On verified death"), ("inactivity_1y", "After 12 months inactivity"),
                         ("authorized", "Authorized transfer event"), ("manual", "Manual / on request")],
                default="death", max_length=20,
            ),
        ),
        migrations.AddField(
            model_name="beneficiary", name="notes",
            field=models.TextField(blank=True, default="", max_length=2000),
        ),
        migrations.AddField(
            model_name="beneficiary", name="certificate_no", field=models.CharField(max_length=20, null=True),
        ),
        migrations.AddField(model_name="beneficiary", name="version", field=models.PositiveIntegerField(default=1)),
        migrations.AddField(model_name="beneficiary", name="updated_at", field=models.DateTimeField(auto_now=True)),
        migrations.RunPython(_numbers, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="beneficiary", name="certificate_no", field=models.CharField(max_length=20, unique=True),
        ),
        migrations.AddConstraint(
            model_name="beneficiary",
            constraint=models.UniqueConstraint(
                condition=~Q(email=""), fields=("holder", "email"), name="uniq_beneficiary_email",
            ),
        ),
        migrations.AddField(
            model_name="estateclaim", name="beneficiary",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="claims",
                to="transfers.beneficiary",
            ),
        ),
        migrations.CreateModel(
            name="BeneficiaryDocument",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("file", models.FileField(max_length=255,
                                          upload_to=apps.core.private_media.PrivateUpload("estate_claims"))),
                ("filename", models.CharField(max_length=200)),
                ("content_type", models.CharField(max_length=60)),
                ("size", models.PositiveIntegerField(default=0)),
                ("uploaded_at", models.DateTimeField(auto_now_add=True)),
                ("beneficiary", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                                  related_name="documents", to="transfers.beneficiary")),
            ],
            options={"ordering": ["uploaded_at"]},
        ),
    ]
