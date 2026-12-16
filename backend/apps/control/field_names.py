"""M15-C3: the names of the record fields an audit diff or an access-log detail names, in both languages —
the audit trail and its files read "Status: pending → approved" / "الحالة: معلق ← معتمد", not code names.
A field not listed reads as its humanized English name."""
from __future__ import annotations

FIELD_NAMES: dict[str, tuple[str, str]] = {
    # people and accounts
    "user": ("User", "المستخدم"), "email": ("Email", "البريد الإلكتروني"), "full_name": ("Full name", "الاسم الكامل"),
    "name": ("Name", "الاسم"), "name_ar": ("Arabic name", "الاسم بالعربية"), "contact_name": ("Contact name", "اسم جهة الاتصال"),
    "role": ("Role", "الدور"), "role_status": ("Role status", "حالة الدور"), "role_verified_at": ("Role verified", "تاريخ اعتماد الدور"),
    "is_active": ("Active", "نشط"), "is_staff": ("Staff account", "حساب موظف"), "is_superuser": ("Superuser", "مستخدم خارق"),
    "is_test": ("Test data", "بيانات اختبار"), "is_email_verified": ("Email verified", "البريد موثّق"),
    "is_us_citizen": ("US citizen", "مواطن أمريكي"), "date_joined": ("Joined", "تاريخ التسجيل"),
    "password": ("Password", "كلمة المرور"), "totp_enabled": ("Two-factor sign-in", "التحقق الثنائي"),
    "groups": ("Groups", "المجموعات"), "user_permissions": ("Permissions", "الصلاحيات"), "permissions": ("Permissions", "الصلاحيات"),
    "language": ("Language", "اللغة"), "country": ("Country", "الدولة"), "city": ("City", "المدينة"),
    "relationship": ("Relationship", "صلة القرابة"), "id_type": ("Identity document", "وثيقة الهوية"),
    "id_number": ("Document number", "رقم الوثيقة"), "phone": ("Phone", "الهاتف"), "percent": ("Share %", "النسبة %"),
    "scope": ("Coverage", "ما يشمله"), "trigger": ("Transfer condition", "شرط النقل"),
    "certificate_no": ("Certificate no.", "رقم الشهادة"), "version": ("Version", "الإصدار"),
    "ip_address": ("IP address", "عنوان IP"), "user_agent": ("Browser", "المتصفح"), "last_seen_at": ("Last seen", "آخر ظهور"),
    "referral_code": ("Referral code", "رمز الإحالة"), "referred_by_broker": ("Referred by broker", "الوسيط المُحيل"),
    "owner": ("Owner", "المالك"), "assignee": ("Owner (assigned)", "المسؤول"), "broker": ("Broker", "الوسيط"),
    "developer": ("Developer", "المطور"), "developer_account": ("Developer account", "حساب المطور"),
    "maker": ("Requested by", "مقدم الطلب"), "checker": ("Decided by", "صاحب القرار"),
    "created_by": ("Created by", "أنشأه"), "approved_by": ("Approved by", "اعتمده"), "prepared_by": ("Prepared by", "أعدّه"),
    "resolved_by": ("Resolved by", "عالجه"),
    # money
    "amount": ("Amount", "المبلغ"), "amount_invested": ("Amount invested", "المبلغ المستثمر"), "currency": ("Currency", "العملة"),
    "balance": ("Balance", "الرصيد"), "current_balance": ("Current balance", "الرصيد الحالي"),
    "balance_before": ("Balance before", "الرصيد قبل"), "balance_after": ("Balance after", "الرصيد بعد"),
    "reserved": ("Held for withdrawals", "المحجوز للسحب"), "fee_amount": ("Fee", "الرسوم"), "gross": ("Gross", "الإجمالي"),
    "discount_amount": ("Discount", "الخصم"), "paid_amount": ("Paid", "المدفوع"), "commission": ("Commission", "العمولة"),
    "commission_rate": ("Commission rate", "نسبة العمولة"), "pending_commission": ("Commission due", "العمولة المستحقة"),
    "total_commission_earned": ("Commission earned", "إجمالي العمولة المكتسبة"), "reinvested_amount": ("Reinvested", "المُعاد استثماره"),
    "price_per_token": ("Price per unit", "سعر الوحدة"), "token_amount": ("Units", "الوحدات"), "tokens_minted": ("Units issued", "الوحدات المُصدرة"),
    "token_symbol": ("Unit symbol", "رمز الوحدة"), "total_value_usd": ("Total value (USD)", "القيمة الإجمالية (دولار)"),
    "rate_applied": ("Rate applied", "السعر المطبق"), "rate_to_usd": ("Rate to USD", "السعر مقابل الدولار"), "rate_date": ("Rate date", "تاريخ السعر"),
    "expected_yield_percent": ("Expected yield %", "العائد المتوقع %"), "ownership_percentage": ("Ownership %", "نسبة الملكية %"),
    "rent_collected_usd": ("Rent collected (USD)", "الإيجار المحصّل (دولار)"), "expenses_usd": ("Expenses (USD)", "المصروفات (دولار)"),
    "payment_method": ("Payment method", "طريقة الدفع"), "payment_status": ("Payment status", "حالة الدفع"), "method": ("Method", "الطريقة"),
    "provider": ("Provider", "المزوّد"), "entry_type": ("Entry type", "نوع القيد"), "memo": ("Memo", "البيان"),
    "is_installment": ("Installment", "بالتقسيط"), "is_installment_payoff": ("Installment payoff", "سداد كامل للأقساط"),
    "payout_reference": ("Transfer reference", "مرجع التحويل"), "destination_label": ("Destination", "الوجهة"),
    "stripe_payment_intent_id": ("Stripe payment", "دفعة Stripe"),
    # bank
    "bank_name": ("Bank", "البنك"), "account_holder": ("Account holder", "صاحب الحساب"),
    "account_number_masked": ("Account number", "رقم الحساب"), "account_number_encrypted": ("Account number (encrypted)", "رقم الحساب (مشفّر)"),
    "counterparty": ("Counterparty", "الطرف المقابل"), "booked_on": ("Booked on", "تاريخ القيد"),
    "is_default_deposit": ("Default for deposits", "الافتراضي للإيداع"), "is_default_payout": ("Default for payouts", "الافتراضي للصرف"),
    # records and links
    "status": ("Status", "الحالة"), "kind": ("Type", "النوع"), "reason": ("Reason", "السبب"), "result": ("Result", "النتيجة"),
    "reference": ("Reference", "المرجع"), "description": ("Description", "الوصف"), "label": ("Label", "التسمية"),
    "title": ("Title", "العنوان"), "code": ("Code", "الرمز"), "details": ("Details", "التفاصيل"), "purpose": ("Purpose", "الغرض"),
    "resolution": ("Resolution", "المعالجة"), "source": ("Source", "المصدر"), "source_type": ("Source type", "نوع المصدر"),
    "before": ("Before", "قبل"), "after": ("After", "بعد"), "payload": ("Request", "الطلب"),
    "property": ("Property", "العقار"), "property_name": ("Property", "العقار"), "property_slug": ("Property", "العقار"),
    "project": ("Project", "المشروع"), "investment": ("Purchase", "الشراء"), "distribution": ("Distribution", "التوزيع"),
    "account": ("Account", "الحساب"), "matched_type": ("Matched to", "طُوبق مع"), "matched_id": ("Matched record", "السجل المطابق"),
    "target_type": ("Record type", "نوع السجل"), "target_ref": ("Record", "السجل"), "target_label": ("Description", "الوصف"),
    "file": ("File", "الملف"), "file_format": ("File format", "صيغة الملف"), "internal_file": ("Internal file", "الملف الداخلي"),
    "external_file": ("External file", "الملف الخارجي"), "tables_file": ("Tables file", "ملف الجداول"),
    "document_index": ("Document index", "فهرس المستندات"), "figures": ("Figures", "الأرقام"), "data_hash": ("Data fingerprint", "بصمة البيانات"),
    "config": ("Settings", "الإعدادات"), "sections": ("Sections", "الأقسام"), "recipients": ("Recipients", "المستلمون"),
    "frequency": ("Frequency", "التكرار"), "next_run_at": ("Next run", "التشغيل التالي"), "is_shared": ("Shared", "مشترك"),
    "library_code": ("Report", "التقرير"), "template": ("Template", "القالب"), "last_job": ("Last run", "آخر تشغيل"),
    "period_start": ("Period start", "بداية الفترة"), "period_end": ("Period end", "نهاية الفترة"), "period_label": ("Period", "الفترة"),
    "as_of": ("As of", "حتى تاريخ"), "completion_percent": ("Completion %", "نسبة الإنجاز %"), "legal_entity": ("Legal entity", "الكيان القانوني"),
    "retention_years": ("Retention (years)", "مدة الاحتفاظ (سنوات)"), "expiry_warning_days": ("Expiry warning (days)", "التنبيه قبل الانتهاء (أيام)"),
    "archive_sumsub": ("Archive verification files", "أرشفة ملفات التحقق"), "archive_local_uploads": ("Archive uploads", "أرشفة المرفوعات"),
    "auto_archive_new": ("Archive new documents", "أرشفة المستندات الجديدة"),
    # dates
    "created_at": ("Created", "تاريخ الإنشاء"), "applied_at": ("Applied", "تاريخ التقديم"), "approved_at": ("Approved", "تاريخ الاعتماد"),
    "decided_at": ("Decided", "تاريخ القرار"), "paid_at": ("Paid", "تاريخ الدفع"), "processed_at": ("Processed", "تاريخ المعالجة"),
    "prepared_at": ("Prepared", "تاريخ الإعداد"), "resolved_at": ("Resolved", "تاريخ المعالجة"),
    # access-log details
    "entity": ("Record kind", "نوع السجل"), "screen": ("Screen", "الشاشة"), "rows": ("Rows", "الصفوف"), "format": ("Format", "الصيغة"),
    "include_test": ("Test data included", "تشمل بيانات الاختبار"), "job": ("Download", "التنزيل"), "query": ("Query", "الاستعلام"),
    "period": ("Period", "الفترة"), "folder": ("Folder", "المجلد"), "via": ("Opened from", "فُتح من"), "what": ("What", "ما عُرض"),
    "fields": ("Fields", "الحقول"), "document_type": ("Document type", "نوع المستند"), "note": ("Note", "ملاحظة"),
    "at": ("At", "التوقيت"), "count": ("Count", "العدد"), "keys": ("Entries", "البنود"), "more": ("More", "المزيد"),
    "filters": ("Filters", "الفلاتر"), "q": ("Search", "البحث"), "dataset": ("List", "القائمة"), "report": ("Report", "التقرير"),
    # data dictionary, bank matching, report corrections
    "owner_team": ("Owner team", "الفريق المسؤول"), "definition_en": ("Definition (English)", "التعريف (بالإنجليزية)"),
    "definition_ar": ("Definition (Arabic)", "التعريف (بالعربية)"), "approved": ("Approved", "معتمد"),
    "method": ("Calculation", "طريقة الحساب"), "matched": ("Matched to", "طُوبق مع"),
    "value_now": ("Corrected value", "القيمة المصححة"), "explanation": ("Explanation", "التوضيح"),
    "edited_by": ("Changed by", "عدّله"), "data_completion_notes": ("Data completion notes", "ملاحظات اكتمال البيانات"),
}


def team_names() -> dict[str, tuple[str, str]]:
    """A team (the owner of a definition) is a staff role: read by the role's name."""
    from .permissions import BUILTIN_ROLES

    return {code: (en, ar) for code, en, ar, *_ in BUILTIN_ROLES}


def field_label(key: str, lang: str = "en") -> str:
    n = FIELD_NAMES.get(key)
    if n:
        return n[1] if lang == "ar" else n[0]
    return key.replace("_", " ").capitalize()
