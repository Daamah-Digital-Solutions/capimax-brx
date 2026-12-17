"""
The starting lists of the registers: the platforms, the editable categories the client named, the
providers the client named (Sumsub, Stripe, PayPal, NOWPayments, bank transfers — no prices: the
agreed prices are entered from the contracts), the two extra roles (technology, rights documents
review), and the default reminders. Legal entities are not seeded: they are entered by the client.
The operating-result definition is a proposal until someone approves it on the settings screen.
"""
from django.db import migrations

PLATFORMS = (("brx", "Capimax BRX", "Capimax BRX"), ("propshare", "Capimax PropShare", "Capimax PropShare"),
             ("shared", "Shared (both platforms)", "مشترك (المنصتان)"))
DEPARTMENTS = (("technology", "Technology", "التقنية"), ("marketing", "Marketing", "التسويق"),
               ("finance", "Finance", "المالية"), ("legal", "Legal", "القانونية"),
               ("operations", "Operations", "العمليات"), ("administration", "Administration", "الإدارة"))
EXPENSE_CATEGORIES = (("technology", "Technology", "تقنية"), ("marketing", "Marketing", "تسويق"),
                      ("salaries", "Salaries", "رواتب"), ("legal", "Legal", "قانونية"),
                      ("accounting", "Accounting", "محاسبية"), ("administrative", "Administrative", "إدارية"),
                      ("provider_fees", "Provider fees", "رسوم مزودي الخدمات"), ("other", "Other", "أخرى"))
PROVIDER_CATEGORIES = (("payments", "Payment gateway", "بوابة دفع"),
                       ("identity", "Identity verification", "التحقق من الهوية"),
                       ("banking", "Banking", "خدمات بنكية"),
                       ("infrastructure", "Hosting & infrastructure", "الاستضافة والبنية التحتية"),
                       ("software", "Software & licences", "البرامج والتراخيص"),
                       ("ai", "AI services", "خدمات الذكاء الاصطناعي"), ("other", "Other", "أخرى"))
ASSET_CATEGORIES = (("domain", "Domain", "نطاق"), ("server", "Server / VPS", "خادم / VPS"),
                    ("hosting", "Hosting", "استضافة"), ("database", "Database", "قاعدة بيانات"),
                    ("storage", "Storage", "تخزين"), ("backup", "Backup", "نسخ احتياطي"),
                    ("email", "E-mail", "بريد إلكتروني"), ("software", "Software", "برنامج"),
                    ("development", "Development", "تطوير"), ("maintenance", "Maintenance", "صيانة"),
                    ("ai", "AI service", "خدمة ذكاء اصطناعي"), ("certificate", "Certificate", "شهادة"),
                    ("license", "Licence", "ترخيص"), ("other", "Other", "أخرى"))

# (name, name_ar, category, integration, service, service_ar, basis)
PROVIDERS = (
    ("Sumsub", "Sumsub", "identity", "", "Identity verification", "التحقق من الهوية", "per_verification"),
    ("Stripe", "Stripe", "payments", "stripe", "Card payments", "مدفوعات البطاقات", "per_transaction"),
    ("PayPal", "PayPal", "payments", "", "PayPal payments", "مدفوعات PayPal", "per_transaction"),
    ("NOWPayments", "NOWPayments", "payments", "", "Crypto payments", "مدفوعات العملات الرقمية", "per_transaction"),
    ("Bank transfers", "التحويلات البنكية", "banking", "", "Transfer fees", "رسوم التحويل", "per_transaction"),
)

DEFINITION_EN = (
    "Proposed — to be approved: Operating result = platform revenue recorded in the period (fees and "
    "commissions in the platform ledger) − approved expenses dated in the period − provider fees in the "
    "period that are not booked as an expense (each fee counted once). Amounts in USD at the rate of each "
    "record's date. Records without a USD rate, and expenses not yet approved, are listed as incomplete "
    "and left out of the figure.")
DEFINITION_AR = (
    "مقترح — بانتظار الاعتماد: النتيجة التشغيلية = إيرادات المنصة المسجلة في الفترة (الرسوم والعمولات في "
    "دفتر المنصة) − المصروفات المعتمدة المؤرخة في الفترة − رسوم المزودين في الفترة غير المسجلة كمصروف (كل "
    "رسم يُحتسب مرة واحدة). المبالغ بالدولار بسعر تاريخ كل سجل. السجلات بلا سعر صرف للدولار والمصروفات غير "
    "المعتمدة بعد تُعرض كبيانات غير مكتملة ولا تدخل في الرقم.")


def seed(apps, schema_editor):
    Option = apps.get_model("registers", "Option")
    Provider = apps.get_model("registers", "Provider")
    ProviderService = apps.get_model("registers", "ProviderService")
    RegisterSettings = apps.get_model("registers", "RegisterSettings")
    StaffRole = apps.get_model("control", "StaffRole")

    for kind, rows in (("platform", PLATFORMS), ("department", DEPARTMENTS), ("expense_category", EXPENSE_CATEGORIES),
                       ("provider_category", PROVIDER_CATEGORIES), ("asset_category", ASSET_CATEGORIES)):
        for i, (code, en, ar) in enumerate(rows):
            Option.objects.get_or_create(kind=kind, code=code, defaults={"name_en": en, "name_ar": ar, "sort": i})

    for name, name_ar, cat, integ, svc, svc_ar, basis in PROVIDERS:
        p, _ = Provider.objects.get_or_create(name=name, defaults={
            "name_ar": name_ar, "integration": integ,
            "category": Option.objects.get(kind="provider_category", code=cat)})
        ProviderService.objects.get_or_create(provider=p, name=svc, defaults={"name_ar": svc_ar, "basis": basis})

    RegisterSettings.objects.get_or_create(pk=1, defaults={
        "alert_days": [30, 15, 7], "operating_basis": "accrual",
        "definition_en": DEFINITION_EN, "definition_ar": DEFINITION_AR})

    from apps.registers.access import EXTRA_ROLES
    for code, en, ar, perms, d_en, d_ar in EXTRA_ROLES:
        StaffRole.objects.get_or_create(code=code, defaults={
            "name_en": en, "name_ar": ar, "permissions": perms, "description_en": d_en, "description_ar": d_ar,
            "is_builtin": False})


class Migration(migrations.Migration):
    dependencies = [("registers", "0001_initial"), ("control", "0022_staffrole_register_permissions")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
