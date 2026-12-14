"""Shared helpers for dataset definitions: correlated sub-queries (no join fan-out), choice
labels in English + Arabic, and reference columns."""
from __future__ import annotations

from decimal import Decimal

from django.db.models import Count, DecimalField, ExpressionWrapper, F, FloatField, IntegerField, OuterRef, Subquery, Sum, Value
from django.db.models.functions import Coalesce

from apps.control.refs import ref

from .base import Col


def property_names(**lookup):
    """(English, Arabic) name of one property — how a drill-down pin on it reads."""
    from apps.properties.models import Property

    row = Property.objects.filter(**lookup).values_list("name", "name_ar").first()
    return (row[0], row[1] or row[0]) if row else None

ZERO = Value(Decimal("0"), output_field=DecimalField(max_digits=20, decimal_places=2))

# English names that are not just the stored value capitalised (brands, abbreviations).
EN_NAMES = {"stripe": "Stripe", "nowpayments": "NOWPayments", "lp": "Liquidity provider", "lp_market": "Liquidity market"}


def value_en(v: str) -> str:
    """A stored value ("plan_split", "nowpayments") in English words — the same on screen and in files."""
    if v in EN_NAMES:
        return EN_NAMES[v]
    s = v.replace("_", " ")
    return s[:1].upper() + s[1:]


# Arabic labels for the status / type values used across the platform.
AR = {
    "pending": "قيد الانتظار", "submitted": "مقدم", "approved": "معتمد", "rejected": "مرفوض",
    "suspended": "موقوف", "active": "نشط", "completed": "مكتمل", "failed": "فشل", "processing": "قيد التنفيذ",
    "succeeded": "ناجح", "paid": "مدفوع", "missed": "متأخر", "cancelled": "ملغي", "defaulted": "متعثر",
    "draft": "مسودة", "listed": "معروض", "expired": "منتهي", "sold": "مباع", "held": "محتفظ به",
    "listed_lp": "معروض لمزود السيولة", "listed_secondary": "معروض في السوق الثانوي",
    "provisional": "مؤقتة", "final": "نهائية", "revoked": "ملغاة", "accrued": "مستحقة",
    "open": "مفتوح", "resolved": "محلول", "in_progress": "قيد المعالجة", "dismissed": "مستبعد",
    "credit": "دائن", "debit": "مدين", "posted": "مرحّل", "reversed": "معكوس",
    "scheduled": "مجدول", "waiting": "بانتظار المستلم", "delivered": "مُسلّم",
    "investor": "مستثمر", "developer": "مطور", "owner": "مالك", "broker": "وسيط", "lp": "مزود سيولة",
    "partner": "شريك", "admin": "إدارة", "not_started": "لم يبدأ", "documents_pending": "مستندات ناقصة",
    "under_review": "قيد المراجعة", "pending_verification": "بانتظار التحقق",
    "bank": "تحويل بنكي", "crypto": "عملات رقمية", "card": "بطاقة", "stripe": "Stripe",
    "nowpayments": "NOWPayments", "wallet": "المحفظة", "balance": "رصيد المحفظة",
    "holding": "حيازة", "arrears": "متأخرات", "lp_balance": "رصيد مزود السيولة",
    "outstanding": "أقساط لم تستحق بعد",
    "gift": "هدية", "family": "تحويل عائلي", "estate": "ميراث", "units": "وحدات", "cash": "نقد",
    "monthly": "شهري", "quarterly": "ربع سنوي", "ready": "جاهز", "construction": "قيد الإنشاء",
    "sold-out": "مباع بالكامل", "planned": "مخطط", "under_construction": "قيد الإنشاء",
    "upcoming": "قادم", "closed": "مغلق", "paused": "متوقف", "sold_out": "مباع بالكامل",
    "installment": "تقسيط", "secondary_market": "السوق الثانوي", "lp_market": "سوق السيولة",
    "family_transfer": "تحويل عائلي", "plan_split": "تقسيم خطة", "low": "منخفضة", "medium": "متوسطة",
    "high": "عالية", "residential": "سكني", "commercial": "تجاري", "industrial": "صناعي",
    "mixed": "متعدد الاستخدامات", "hospitality": "ضيافة", "land": "أرض", "archived": "محفوظ لدى كابيماكس", "provider_only": "متاح فقط لدى Sumsub",
    "revenue": "الإيرادات", "client_money": "أموال العملاء", "payable": "المستحقات للأطراف",
    "standard": "عادي", "instant": "فوري", "manual": "يدوي", "buyer": "المشتري", "seller": "البائع",
    "both": "الطرفان", "platform": "المنصة", "general": "عام", "investment": "استثمار",
    "payments": "مدفوعات", "account": "الحساب", "technical": "تقني", "other": "أخرى",
    # reconciliation exceptions
    "amount_mismatch": "اختلاف في المبلغ", "bank_unmatched": "حركة بنكية غير مطابقة",
    "bank_missing": "تحويل بنكي غير موجود في كشف البنك",
    "bank_no_account": "تحويل بنكي بدون حساب بنكي للمنصة",
    "unhandled_event": "إشعار من بوابة الدفع لم تتم معالجته",
    "double_charge": "تحصيل أكثر من مرة لنفس الشراء / الشحن",
    "duplicate_event": "إشعار دفع مكرر", "ledger_diff": "رصيد المحفظة يختلف عن قيودها",
    "overdue_installment": "قسط متأخر", "ownership_diff": "فرق في الملكية",
    "pending_certificate": "استثمار مكتمل بدون شهادة", "reversed_payment": "دفعة معكوسة / مستردة",
    "settlement_failed": "تعذرت تسوية العملية", "transfer_stuck": "تحويل لم يُسلَّم", "unlinked_payment": "دفعة مؤكدة غير مربوطة بعملية شراء",
    "unmatched_withdrawal": "سحب غير مطابق",
    # audit & approvals
    "approve": "اعتماد", "reject": "رفض", "create": "إنشاء", "update": "تعديل", "delete": "حذف",
    "execute": "تعذّر التنفيذ", "request": "طلب اعتماد", "login": "تسجيل دخول", "export": "تصدير",
    "view_document": "عرض مستند", "download_document": "تنزيل مستند", "view_sensitive": "عرض بيانات حساسة",
    "balance_adjustment": "تعديل رصيد", "manual_settlement": "تسوية يدوية", "distribution": "توزيع",
    "commission_payout": "اعتماد عمولة",
    # jobs
    "queued": "في الانتظار", "running": "قيد التشغيل", "done": "جاهز", "approved_report": "تقرير معتمد",
    "archive_documents": "أرشفة المستندات", "funding_pack": "حزمة تمويل", "scheduled_report": "تقرير مجدول",
    "quality": "فحص جودة البيانات", "daily": "يومي", "month_end": "نهاية الشهر",
    # data dictionary entries
    "field": "حقل", "kpi": "مؤشر", "dataset": "مصدر بيانات",
    "snapshot": "لقطة تاريخية", "reconciliation": "مطابقة",
    # ledgers & wallet entries
    "broker_commission": "عمولة وسيط", "broker_payable": "عمولة مستحقة للوسيط", "deposit": "إيداع",
    "dev_fund": "تمويل تجريبي", "earnings": "أرباح", "gift_received": "هدية مستلمة", "gift_returned": "هدية مستردة",
    "gift_sent": "هدية مرسلة", "installment_fee": "رسوم تقسيط", "lp_fee": "رسوم سوق السيولة",
    "lp_market_sale": "بيع في سوق السيولة", "mint": "إصدار", "other_fee": "رسوم أخرى",
    "owner_payable": "مستحقات المالك / المطور", "primary_sale": "بيع أولي", "purchase": "شراء",
    "purchase_fee": "رسوم شراء", "reinvestment": "إعادة استثمار", "secondary_fee": "رسوم السوق الثانوي",
    "secondary_market_purchase": "شراء من السوق الثانوي", "secondary_market_sale": "بيع في السوق الثانوي",
    "fee_to_revenue": "رسوم مأخوذة من أموال العملاء", "gateway_refund": "استرداد عبر بوابة الدفع",
    "family_allocation": "تخصيص عائلي",
    "test": "تجريبي", "transfer": "تحويل", "transfer_fee": "رسوم تحويل / هدية", "withdrawal": "سحب",
    "withdrawal_fee": "رسوم سحب", "withdrawal_refund": "استرداد سحب",
    # reconciliation runs
    "gateway": "تسوية بوابة الدفع", "ledger": "دفتر المحافظ", "onchain": "الملكية على البلوكشين",
    # platform accounts
    "client": "أموال العملاء", "operating": "تشغيلي", "payouts": "مدفوعات للأطراف",
    # parties, projects, properties
    "authorized": "مفوّض", "awaiting_authorization": "بانتظار تفويض المالك", "contacted": "تم التواصل مع المالك",
    "declined": "لم يُدرج", "confirmed": "مؤكد", "invited": "مدعو", "joined": "انضم", "withdrawn": "منسحب",
    "planning": "تخطيط", "phasing": "مراحل", "operations": "تشغيل", "construction_portfolio": "محفظة قيد الإنشاء",
    "ready_portfolio": "محفظة جاهزة", "future": "مستقبلي", "option": "خيار", "property": "عقار",
    "certificates": "الشهادات", "shared": "مشترك مع المالك", "view_only": "اطلاع فقط",
}


# How a purchase was paid, or how its units reached the buyer (Investment.payment_method). A bank transfer
# only tops up a wallet — it never pays a purchase.
PURCHASE_CHANNELS = {
    "card": ("Card", "بطاقة"), "crypto": ("Crypto", "عملات رقمية"), "balance": ("Wallet balance", "رصيد المحفظة"),
    "sukuk": ("Nova Sukuk", "صكوك نوفا"), "pronova": ("Pronova Token", "توكن برونوفا"),
    "secondary_market": ("Secondary market", "السوق الثانوي"), "lp_market": ("Liquidity market", "سوق السيولة"),
    "gift": ("Gift", "هدية"), "family_transfer": ("Family transfer", "تحويل عائلي"), "estate": ("Inheritance", "ميراث"),
    "plan_split": ("Plan split", "تقسيم خطة"),
}
# The blockchain a wallet or contract lives on, and who holds a wallet's keys (apps/wallets/models.py)
NETWORKS = {"bsc-testnet": ("BSC Testnet", "شبكة BSC التجريبية"),
            "bsc-mainnet": ("BNB Smart Chain", "شبكة BNB Smart Chain الرئيسية")}
WALLET_TYPES = {"custodial": ("Custodial (held by the platform)", "تحفظها المنصة")}


def bool_choices(yes: tuple, no: tuple) -> dict:
    """Labels of a true/false value — keyed both as screens and charts read it ("true") and as files do ("True")."""
    return {"true": yes, "false": no, "True": yes, "False": no}


def choices_of(model, field_name) -> dict:
    f = model._meta.get_field(field_name)
    out = {}
    for v, lbl in (f.choices or []):
        en = str(lbl)
        if en and en == en.lower():
            en = en[:1].upper() + en[1:]   # "broker commission" → "Broker commission"
        out[str(v)] = (en, AR.get(str(v), en))
    return out


def sub_sum(model, outer, field, out=None, q=None, on="pk", **filters):
    base = model.objects.filter(**{outer: OuterRef(on)}, **filters)
    if q is not None:
        base = base.filter(q)
    qs = (base.order_by()
          .values(outer).annotate(_s=Sum(field)).values("_s"))
    if out is None:
        return Coalesce(Subquery(qs, output_field=DecimalField(max_digits=20, decimal_places=2)), ZERO)
    return Coalesce(Subquery(qs, output_field=out), Value(0, output_field=out))


def hours_between(start, end):
    """Hours from `start` to `end` (field names or expressions), rounded to 0.1 — in SQL, so the
    figure can be sorted, averaged and grouped like any other column."""
    from django.db.models.functions import Extract, Round

    s = F(start) if isinstance(start, str) else start
    e = F(end) if isinstance(end, str) else end
    return Round(ExpressionWrapper(Extract(e - s, "epoch") / Value(3600.0), output_field=FloatField()), 1)


def sub_count(model, outer, distinct_field=None, q=None, on="pk", **filters):
    agg = Count(distinct_field, distinct=True) if distinct_field else Count("pk")
    base = model.objects.filter(**{outer: OuterRef(on)}, **filters)
    if q is not None:
        base = base.filter(q)
    qs = (base.order_by()
          .values(outer).annotate(_c=agg).values("_c"))
    return Coalesce(Subquery(qs, output_field=IntegerField()), Value(0))


def ref_col(entity, en="Reference", ar="المرجع", link_field="pk"):
    return Col("ref", en, ar, type="ref", value=ref, link=(entity, link_field))


class RoleNames(dict):
    """{role code: (English name, Arabic name)} read live from the staff roles — custom roles added
    later are named too. Behaves as a column's `choices` (screen, filters, files); refreshed at most
    every few seconds so a long export does not query once per row."""

    TTL = 5.0

    def __init__(self):
        super().__init__()
        self._at = 0.0

    def _fresh(self):
        import time

        now = time.monotonic()
        if now - self._at > self.TTL:
            from apps.control.models import StaffRole

            try:
                rows = {r.code: (r.name_en, r.name_ar) for r in StaffRole.objects.only("code", "name_en", "name_ar")}
            except Exception:  # no table yet (early migrations) — names simply stay codes
                rows = {}
            dict.clear(self)
            dict.update(self, rows)
            self._at = now
        return self

    def __contains__(self, k):
        return dict.__contains__(self._fresh(), k)

    def __getitem__(self, k):
        return dict.__getitem__(self._fresh(), k)

    def __iter__(self):
        return dict.__iter__(self._fresh())

    def __len__(self):
        return dict.__len__(self._fresh())

    def __bool__(self):
        return True   # a role column always has labels, even before the first read

    def get(self, k, d=None):
        return dict.get(self._fresh(), k, d)

    def items(self):
        return dict.items(self._fresh())

    def keys(self):
        return dict.keys(self._fresh())

    def values(self):
        return dict.values(self._fresh())


def lp_name(prefix: str = ""):
    """A liquidity provider as named on screen: its company name, or — when it has none — its own
    stable reference (LPR-…, the same one its profile shows). Never blank, so two unnamed providers
    are never merged into one "(none)" bar, and no personal data is used as the fallback."""
    from django.db.models import CharField
    from django.db.models.functions import Cast, Concat, NullIf, Replace, Substr, Upper

    ref = Concat(Value("LPR-"), Upper(Substr(Replace(Cast(f"{prefix}id", CharField()), Value("-"), Value("")), 1, 12)),
                 output_field=CharField())
    name = Coalesce(NullIf(F(f"{prefix}company_name"), Value("")), ref, output_field=CharField())
    if not prefix:
        return name
    from django.db.models import Case, When

    # a record with no provider (yet) stays empty rather than showing a bare "LPR-"
    return Case(When(**{f"{prefix}id__isnull": True}, then=Value(None)), default=name, output_field=CharField())
