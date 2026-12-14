"""Readable names for the record types the audit trail stores ("app.model" codes).

The audit trail keeps the technical code (it is what filters and links use); screens and files show
these names in the reader's language. A type missing here falls back to the model's own name."""
from __future__ import annotations

NAMES: dict[str, tuple[str, str]] = {
    # accounts
    "core.user": ("User account", "حساب مستخدم"),
    "core.profile": ("User profile", "ملف المستخدم"),
    "core.loginsession": ("Login session", "جلسة دخول"),
    "kyc.userkyc": ("Identity verification (KYC)", "التحقق من الهوية (KYC)"),
    "kyc.kycdocument": ("KYC document", "مستند تحقق الهوية"),
    "roles.roleapplication": ("Role application", "طلب دور"),
    "roles.roleapplicationdocument": ("Role application document", "مستند طلب دور"),
    # properties
    "properties.property": ("Property", "عقار"),
    "properties.installmentschedule": ("Installment schedule", "جدول أقساط"),
    "properties.futurecontract": ("Future contract", "عقد مستقبلي"),
    "properties.optioncontract": ("Option contract", "عقد خيار"),
    "properties.sharedownership": ("Shared ownership", "ملكية مشتركة"),
    "properties.propertyphase": ("Property phase", "مرحلة العقار"),
    "properties.portfolioasset": ("Portfolio asset", "أصل في المحفظة"),
    "properties.developerreport": ("Developer report", "تقرير المطوّر"),
    "properties.valuationreport": ("Valuation report", "تقرير تقييم"),
    "properties.spvrecord": ("SPV record", "سجل الشركة ذات الغرض الخاص"),
    "properties.tokenmetadata": ("Smart contract", "عقد ذكي"),
    "properties.propertyfinancials": ("Property financials", "البيانات المالية للعقار"),
    "properties.propertydocument": ("Property document", "مستند عقار"),
    "properties.propertyprice": ("Price change", "تغيير السعر"),
    "properties.propertyunitprice": ("Unit price", "سعر الوحدة"),
    "properties.propertyimage": ("Gallery image", "صورة المعرض"),
    "properties.propertysitephoto": ("Site photo", "صورة الموقع"),
    "properties.pendingupload": ("Pending upload", "رفع معلّق"),
    "properties.developerprofile": ("Developer", "المطوّر"),
    "properties.developerinfo": ("Developer info", "بيانات المطوّر"),
    "properties.insuranceinfo": ("Insurance info", "بيانات التأمين"),
    "properties.marketdata": ("Market data", "بيانات السوق"),
    "properties.amenity": ("Amenity", "مرفق"),
    "properties.landmark": ("Landmark", "معلم قريب"),
    "properties.riskfactor": ("Risk factor", "عامل مخاطرة"),
    "properties.installmentterm": ("Installment term", "شرط تقسيط"),
    "properties.constructionmilestone": ("Construction milestone", "مرحلة إنشاء"),
    "properties.posthandoverbenefit": ("Post-handover benefit", "ميزة بعد التسليم"),
    "properties.propertyfaq": ("Property FAQ", "سؤال شائع عن العقار"),
    # money
    "investments.investment": ("Purchase", "عملية شراء"),
    "installments.installmentplan": ("Installment plan", "خطة تقسيط"),
    "installments.installmentpayment": ("Installment", "قسط"),
    "wallets.userwallet": ("Blockchain wallet", "محفظة بلوكشين"),
    "wallets.walletkeymaterial": ("Wallet key", "مفتاح المحفظة"),
    "wallets.ownershiptoken": ("Ownership token", "توكن ملكية"),
    "wallets.wallettransaction": ("Blockchain transaction", "معاملة بلوكشين"),
    "wallets.userbalance": ("Wallet balance", "رصيد المحفظة"),
    "wallets.balancetransaction": ("Wallet entry", "حركة محفظة"),
    "wallets.withdrawal": ("Withdrawal", "سحب"),
    "wallets.deposit": ("Deposit", "إيداع"),
    "wallets.investorbankaccount": ("Investor bank account", "حساب بنكي للمستثمر"),
    "wallets.investorcryptowallet": ("Investor crypto wallet", "محفظة رقمية للمستثمر"),
    "wallets.stripeconnectaccount": ("Stripe payout account", "حساب سحب Stripe"),
    "wallets.stripecustomer": ("Stripe customer", "عميل Stripe"),
    "wallets.savedcard": ("Saved card", "بطاقة محفوظة"),
    "wallets.paymentmethodauditlog": ("Payment method change", "تغيير وسيلة دفع"),
    "wallets.cardwaitlistentry": ("Card waitlist request", "طلب قائمة انتظار البطاقة"),
    "certificates.certificate": ("Certificate", "شهادة"),
    "payments.payment": ("Payment", "دفعة"),
    "payments.sukukcertificate": ("Sukuk certificate", "شهادة صكوك"),
    "payments.novapledge": ("Nova pledge", "تعهد Nova"),
    "distributions.distribution": ("Return distribution", "توزيع عوائد"),
    "distributions.distributionpayout": ("Return payout", "صرف عائد"),
    # liquidity providers & market
    "lp.liquidityprovider": ("Liquidity provider", "مزوّد سيولة"),
    "lp.lptransaction": ("LP transaction", "معاملة مزوّد سيولة"),
    "lp.lpdocument": ("LP document", "مستند مزوّد سيولة"),
    "lp.lpkybdocument": ("LP KYB document", "مستند KYB لمزوّد السيولة"),
    "lp.lpmarketlisting": ("LP market listing", "عرض مزوّد سيولة في السوق"),
    "lp.lpholding": ("LP holding", "حيازة مزوّد سيولة"),
    "secondary_market.secondarymarketlisting": ("Market listing", "عرض في السوق الثانوي"),
    "transfers.unittransfer": ("Unit transfer", "نقل وحدات"),
    "transfers.beneficiary": ("Beneficiary", "مستفيد"),
    "transfers.estatecertificate": ("Estate certificate", "شهادة تركة"),
    "transfers.estateclaim": ("Estate claim", "مطالبة تركة"),
    # family
    "family.familyaccount": ("Family account", "حساب عائلي"),
    "family.familybankaccount": ("Family bank account", "حساب بنكي عائلي"),
    "family.familytransferschedule": ("Family transfer schedule", "جدول تحويلات عائلية"),
    "family.familyaccrual": ("Family accrual", "استحقاق عائلي"),
    "family.familytransaction": ("Family transaction", "معاملة عائلية"),
    # parties
    "broker.brokerprofile": ("Broker", "وسيط"),
    "broker.brokercommission": ("Broker commission", "عمولة وسيط"),
    "broker.brokerlead": ("Broker referral", "إحالة وسيط"),
    "broker.brokerleaddocument": ("Broker referral document", "مستند إحالة وسيط"),
    "owner.ownerprofile": ("Property owner", "مالك عقار"),
    "owner.propertysubmission": ("Property submission", "طلب إدراج عقار"),
    "owner.submissiondocument": ("Submission document", "مستند طلب إدراج"),
    "owner.ownerkybdocument": ("Owner KYB document", "مستند KYB للمالك"),
    "owner_documents.ownerdocument": ("Owner document", "مستند مالك"),
    "developer.developerprofile": ("Developer", "مطوّر"),
    "developer.developerkybdocument": ("Developer KYB document", "مستند KYB للمطوّر"),
    "partners.partnerprofile": ("Partner", "شريك"),
    "partners.assignment": ("Partner assignment", "تكليف شريك"),
    "partners.deliverable": ("Deliverable", "مُخرَج"),
    "partners.deliverabledocument": ("Deliverable document", "مستند مُخرَج"),
    "partners.assignmentevent": ("Assignment event", "حدث تكليف"),
    "partners.partnerkybdocument": ("Partner KYB document", "مستند KYB للشريك"),
    # platform
    "pwa.pwasettings": ("App settings", "إعدادات التطبيق"),
    "support.supportticket": ("Support ticket", "تذكرة دعم"),
    "support.supportticketmessage": ("Support reply", "رد دعم"),
    "notifications.notification": ("Notification", "إشعار"),
    "notifications.notificationpreference": ("Notification preference", "تفضيل الإشعارات"),
    "notifications.messagebroadcast": ("Message to users", "رسالة للمستخدمين"),
    "notifications.platformmessage": ("Inbox message", "رسالة في الصندوق"),
    "private_file": ("Private file", "ملف خاص"),
    # control center
    "control.staffrole": ("Staff role", "دور موظف"),
    "control.staffroleassignment": ("Staff role assignment", "إسناد دور لموظف"),
    "control.auditlog": ("Audit entry", "قيد تدقيق"),
    "control.approvalrequest": ("Approval request", "طلب موافقة"),
    "control.controljob": ("Background job", "مهمة خلفية"),
    "control.project": ("Project", "مشروع"),
    "control.propertyownerlink": ("Property owner link", "ربط مالك بعقار"),
    "control.platformbankaccount": ("Platform bank account", "حساب بنكي للمنصة"),
    "control.bankstatementline": ("Bank statement line", "سطر كشف بنكي"),
    "control.paymentevent": ("Payment gateway event", "حدث بوابة دفع"),
    "control.fxrate": ("Exchange rate", "سعر صرف"),
    "control.platformledgerentry": ("Platform ledger entry", "قيد في دفتر المنصة"),
    "control.rentperiod": ("Rent period", "فترة إيجار"),
    "control.archiveddocument": ("Archived document", "مستند مؤرشف"),
    "control.archivepolicy": ("Archive policy", "سياسة الأرشفة"),
    "control.snapshot": ("Snapshot", "لقطة بيانات"),
    "control.snapshotrow": ("Snapshot row", "سطر لقطة بيانات"),
    "control.reconciliationrun": ("Reconciliation run", "تشغيل مطابقة"),
    "control.reconexception": ("Reconciliation exception", "استثناء مطابقة"),
    "control.datadictionaryentry": ("Data dictionary entry", "مدخل قاموس البيانات"),
    "control.reporttemplate": ("Report template", "قالب تقرير"),
    "control.reportschedule": ("Scheduled report", "تقرير مجدول"),
    "control.approvedreport": ("Approved report", "تقرير معتمد"),
    "control.reportcorrection": ("Report correction", "تصحيح تقرير"),
    "control.fundingpack": ("Funding pack", "حزمة تمويل"),
    "control.contractcheck": ("Contract check", "فحص عقد"),
    # things that are not one stored record (views, exports, screens)
    "control.report": ("Report", "تقرير"),
    "control.dashboard": ("Dashboard", "لوحة المؤشرات"),
    "control.dataset": ("Data list", "قائمة بيانات"),
    "control.quality": ("Data quality", "جودة البيانات"),
    "control.dictionary": ("Data dictionary entry", "بند في دليل البيانات"),
    "control.investor": ("Investor", "مستثمر"),
    "control.property": ("Property", "عقار"),
    "control.developer": ("Developer", "مطوّر"),
    "control.broker": ("Broker", "وسيط"),
    "control.owner": ("Property owner", "مالك عقار"),
    "control.lp": ("Liquidity provider", "مزوّد سيولة"),
    "control.partner": ("Partner", "شريك"),
}


def type_name(code: str) -> tuple[str, str]:
    """(English, Arabic) name of an audit record type; unknown codes use the model's own name."""
    code = (code or "").lower()
    if code in NAMES:
        return NAMES[code]
    try:
        from django.apps import apps

        model = apps.get_model(code)
        en = str(model._meta.verbose_name)
        en = en[:1].upper() + en[1:]
        return en, en
    except Exception:
        tail = code.rsplit(".", 1)[-1].replace("_", " ").strip()
        en = tail[:1].upper() + tail[1:] if tail else code
        return en, en


class RecordTypeNames(dict):
    """Behaves as a column's `choices`: every known code plus any code met at runtime."""

    def __init__(self):
        super().__init__(NAMES)

    def __contains__(self, key):
        if isinstance(key, str) and key and not dict.__contains__(self, key):
            dict.__setitem__(self, key, type_name(key))
        return dict.__contains__(self, key)

    def get(self, key, default=None):
        return self[key] if key in self else default

    def __missing__(self, key):
        val = type_name(key)
        dict.__setitem__(self, key, val)
        return val


def default_label(instance) -> bool:
    """True when the model has no readable __str__ (Django's 'X object (pk)')."""
    from django.db import models

    return type(instance).__str__ is models.Model.__str__
