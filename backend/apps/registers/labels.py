"""English and Arabic names of every stored value of the registers — one place, used by the lists,
the record screens, the files and the alerts."""
from __future__ import annotations

BASIS = {
    "per_transaction": ("Per transaction", "لكل معاملة"),
    "per_verification": ("Per verification", "لكل عملية تحقق"),
    "usage": ("By usage", "حسب الاستخدام"),
    "monthly": ("Monthly subscription", "اشتراك شهري"),
    "annual": ("Annual subscription", "اشتراك سنوي"),
    "one_time": ("One-time payment", "دفعة لمرة واحدة"),
}
FEE_KIND = {
    "charge": ("Charge", "رسم"),
    "refund": ("Refund", "استرداد"),
    "settlement": ("Settlement", "تسوية"),
    "reversal": ("Reversed fee", "رسم معكوس"),
}
ORIGIN = {
    "auto": ("Imported automatically", "مستورد آلياً"),
    "file": ("Imported from a file", "مستورد من ملف"),
    "manual": ("Entered manually", "مُدخل يدوياً"),
}
FEE_PAYMENT = {
    "unpaid": ("Unpaid", "غير مدفوع"),
    "partly_paid": ("Partly paid", "مدفوع جزئياً"),
    "paid": ("Paid", "مدفوع"),
    "deducted": ("Deducted at source", "مخصوم من المصدر"),
    "refunded": ("Refunded", "مسترد"),
    "cancelled": ("Cancelled", "ملغى"),
}
BORNE_BY = {
    "platform": ("The platform", "المنصة"),
    "investor": ("The investor", "المستثمر"),
    "shared": ("Shared", "مشترك"),
    "partner": ("A partner", "شريك"),
}
CRITICALITY = {
    "critical": ("Critical", "حرجة"),
    "high": ("High", "عالية"),
    "medium": ("Medium", "متوسطة"),
    "low": ("Low", "منخفضة"),
}
ASSET_STATUS = {
    "active": ("Active", "فعالة"),
    "due": ("Due for renewal", "مستحقة للتجديد"),
    "suspended": ("Suspended", "موقوفة"),
    "cancelled": ("Cancelled", "ملغاة"),
}
CYCLE = {
    "monthly": ("Monthly", "شهري"),
    "quarterly": ("Quarterly", "ربع سنوي"),
    "annual": ("Annual", "سنوي"),
    "multi_year": ("Several years", "عدة سنوات"),
    "one_time": ("One-time", "لمرة واحدة"),
    "usage": ("By usage", "حسب الاستخدام"),
}
RESTORE = {
    "passed": ("Restored successfully", "نجحت الاستعادة"),
    "partial": ("Partly restored", "استعادة جزئية"),
    "failed": ("Restore failed", "فشلت الاستعادة"),
}
RENEWAL_STATE = {
    "overdue": ("Overdue", "متأخر"),
    "due_soon": ("Due soon", "يستحق قريباً"),
    "ok": ("Not due yet", "لم يحن موعده"),
    "none": ("No date", "بلا تاريخ"),
    "closed": ("Cancelled / suspended", "ملغى / موقوف"),
}
EVENT = {
    "renewed": ("Renewal completed", "تم التجديد"),
    "changed": ("Changed", "تعديل"),
    "action": ("Action taken", "إجراء"),
    "suspended": ("Suspended", "إيقاف"),
    "cancelled": ("Cancelled", "إلغاء"),
    "reactivated": ("Reactivated", "إعادة تفعيل"),
    "restore_test": ("Backup restore test", "اختبار استعادة النسخة الاحتياطية"),
    "note": ("Note", "ملاحظة"),
}
METHOD = {
    "bank_transfer": ("Bank transfer", "تحويل بنكي"),
    "card": ("Card", "بطاقة"),
    "cash": ("Cash", "نقداً"),
    "crypto": ("Crypto", "عملات رقمية"),
    "deducted": ("Deducted by the provider", "مخصوم من المزود"),
    "other": ("Other", "أخرى"),
}
EXPENSE_STATUS = {
    "draft": ("Draft", "مسودة"),
    "in_review": ("Under review", "قيد المراجعة"),
    "approved": ("Approved", "معتمد"),
    "partly_paid": ("Partly paid", "مدفوع جزئياً"),
    "paid": ("Fully paid", "مدفوع بالكامل"),
    "rejected": ("Rejected", "مرفوض"),
    "cancelled": ("Cancelled", "ملغى"),
}
EXPENSE_SOURCE = {
    "manual": ("Entered manually", "مُدخل يدوياً"),
    "provider_fee": ("Provider fee", "رسم مزود خدمة"),
    "asset": ("Technical asset renewal", "تجديد أصل تقني"),
    "recurring": ("Recurring expense", "مصروف متكرر"),
}
DECISION = {
    "submitted": ("Sent for review", "أُرسل للمراجعة"),
    "approved": ("Approved", "اعتُمد"),
    "rejected": ("Rejected", "رُفض"),
    "returned": ("Returned to draft", "أُعيد إلى المسودة"),
    "cancelled": ("Cancelled", "أُلغي"),
}
FREQUENCY = {
    "monthly": ("Monthly", "شهري"),
    "quarterly": ("Quarterly", "ربع سنوي"),
    "annual": ("Annual", "سنوي"),
}
SUBJECT = {
    "platform": ("Platform", "منصة"),
    "website": ("Website", "موقع إلكتروني"),
    "app": ("Application", "تطبيق"),
    "source_code": ("Source code", "كود مصدري"),
    "repository": ("Code repository", "مستودع كود"),
    "smart_contract": ("Smart contract", "عقد ذكي"),
    "contract_factory": ("Smart-contract factory", "مصنع العقود الذكية"),
    "database": ("Database", "قاعدة بيانات"),
    "design": ("Designs", "تصاميم"),
    "content": ("Content", "محتوى"),
    "trademark": ("Trademark", "علامة تجارية"),
    "trade_name": ("Trade name", "اسم تجاري"),
    "domain": ("Domain name", "اسم نطاق"),
    "server": ("Server / hosting account", "حساب خادم / استضافة"),
    "email": ("E-mail service", "خدمة بريد إلكتروني"),
    "cloud": ("Cloud service", "خدمة سحابية"),
    "software": ("Software", "برنامج"),
    "ai": ("AI service", "خدمة ذكاء اصطناعي"),
    "certificate": ("Certificate", "شهادة"),
    "license": ("Licence", "ترخيص"),
    "subscription": ("Subscription", "اشتراك"),
}
RIGHT_TYPE = {
    "ownership": ("Ownership", "ملكية"),
    "license": ("Licence to use", "ترخيص باستخدام"),
    "subscription": ("Subscription", "اشتراك"),
    "account_management": ("Right to manage the account", "حق إدارة الحساب"),
    "assignment": ("Assignment of rights", "تنازل عن الحقوق"),
    "other": ("Other", "أخرى"),
}
RIGHT_STATUS = {
    "draft": ("Draft", "مسودة"),
    "pending_review": ("Pending review", "بانتظار المراجعة"),
    "approved": ("Approved", "معتمد"),
    "expired": ("Expired", "منتهي"),
    "rejected": ("Returned by the reviewer", "أعاده المراجع"),
}
ANSWER = {
    "yes": ("Yes", "نعم"),
    "no": ("No", "لا"),
    "limited": ("Limited", "مقيد"),
    "unclear": ("Not stated", "غير مذكور"),
}
COMPLETENESS = {
    "complete": ("Complete", "مكتمل"),
    "incomplete": ("Incomplete", "غير مكتمل"),
    "no_list": ("No documents required yet", "لم تُحدد المستندات المطلوبة"),
}
DOC_TYPE = {
    "invoice": ("Invoice", "فاتورة"),
    "receipt": ("Receipt", "إيصال"),
    "contract": ("Contract", "عقد"),
    "payment_proof": ("Proof of payment / transfer", "إثبات سداد / تحويل"),
    "purchase_order": ("Purchase order", "أمر شراء"),
    "statement": ("Provider statement", "كشف المزود"),
    "license": ("Licence", "ترخيص"),
    "technical": ("Technical document", "مستند فني"),
    "development_contract": ("Development contract", "عقد تطوير"),
    "assignment": ("Assignment of rights", "تنازل عن الحقوق"),
    "handover": ("Handover / acceptance record", "محضر تسليم واستلام"),
    "license_agreement": ("Licence agreement", "اتفاقية ترخيص"),
    "maintenance": ("Maintenance agreement", "اتفاقية صيانة"),
    "registration": ("Registration certificate", "شهادة تسجيل"),
    "account_transfer": ("Proof of account transfer / access", "إثبات نقل الحساب / الصلاحيات"),
    "correspondence": ("Supporting correspondence", "مراسلات مؤيدة"),
    "other": ("Other", "أخرى"),
}
DOC_STATUS = {
    "pending": ("Pending review", "بانتظار المراجعة"),
    "approved": ("Approved", "معتمد"),
    "rejected": ("Rejected", "مرفوض"),
    "expired": ("Expired", "منتهي"),
    "withdrawn": ("Withdrawn", "مسحوب"),
}
SCAN = {
    "clean": ("Checked — no threat found", "فُحص — لا تهديد"),
    "checked": ("File type checked (no antivirus on this server)", "فُحص نوع الملف (لا يوجد برنامج مكافحة فيروسات على الخادم)"),
    "infected": ("Threat found — blocked", "وُجد تهديد — حُجب"),
}
RECORD_TYPE = {
    "provider": ("Provider", "مزود خدمة"),
    "fee": ("Provider fee", "رسم مزود"),
    "asset": ("Technical asset", "أصل تقني"),
    "expense": ("Expense", "مصروف"),
    "right": ("Right / ownership record", "سجل حق / ملكية"),
}
ALERT_KIND = {
    "renewal": ("Renewal due", "تجديد مستحق"),
    "expiry": ("Service ends", "انتهاء الخدمة"),
    "right_expiry": ("Right expires", "انتهاء الحق"),
    "document_expiry": ("Document expires", "انتهاء المستند"),
    "incomplete": ("Incomplete file", "ملف غير مكتمل"),
    "expense_due": ("Expense payment due", "استحقاق سداد مصروف"),
}
ALERT_STATUS = {
    "open": ("Open", "مفتوح"),
    "done": ("Done", "منجز"),
    "dismissed": ("Dismissed", "مستبعد"),
}
OPTION_KIND = {
    "platform": ("Platforms", "المنصات"),
    "legal_entity": ("Legal entities", "الكيانات القانونية"),
    "department": ("Departments", "الأقسام"),
    "expense_category": ("Expense categories", "تصنيفات المصروفات"),
    "provider_category": ("Provider categories", "تصنيفات المزودين"),
    "asset_category": ("Asset categories", "تصنيفات الأصول"),
}

INTEGRATION = {"stripe": ("Stripe (read from the gateway)", "Stripe (يُقرأ من البوابة)")}

ALL = {
    "integration": INTEGRATION, "basis": BASIS, "fee_kind": FEE_KIND, "origin": ORIGIN, "fee_payment": FEE_PAYMENT, "borne_by": BORNE_BY,
    "criticality": CRITICALITY, "asset_status": ASSET_STATUS, "cycle": CYCLE, "restore": RESTORE,
    "renewal_state": RENEWAL_STATE, "event": EVENT, "method": METHOD, "expense_status": EXPENSE_STATUS,
    "expense_source": EXPENSE_SOURCE, "decision": DECISION, "frequency": FREQUENCY, "subject": SUBJECT,
    "right_type": RIGHT_TYPE, "right_status": RIGHT_STATUS, "answer": ANSWER, "completeness": COMPLETENESS,
    "doc_type": DOC_TYPE, "doc_status": DOC_STATUS, "scan": SCAN, "record_type": RECORD_TYPE,
    "alert_kind": ALERT_KIND, "alert_status": ALERT_STATUS, "option_kind": OPTION_KIND,
}


def name(table: dict, value, lang: str = "en") -> str:
    pair = table.get(str(value or ""))
    if not pair:
        return str(value or "")
    return pair[1] if lang == "ar" else pair[0]
