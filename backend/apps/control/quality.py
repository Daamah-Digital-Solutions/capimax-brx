"""
M14-S2 — data quality: missing fields, duplicate records and unlinked transactions.

Every check is a filter over one dataset, so its number opens exactly the records it counts
(`dq=<code>` on that dataset's list, P-01). A check whose source holds no records at all is shown
as "no data" — never as a reassuring 0 (M14-C3: a true zero is not the same as unavailable).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from django.db.models import Count, Exists, F, OuterRef, Q, Subquery

from .datasets import base as ds_base


@dataclass(frozen=True)
class Check:
    code: str
    group: str          # missing | duplicate | unlinked
    dataset: str
    en: str
    ar: str
    apply: Callable     # queryset of the dataset → the records with the problem
    severity: str = "medium"   # high | medium | low
    fix_en: str = ""
    fix_ar: str = ""


GROUPS = {
    "missing": ("Missing fields", "حقول ناقصة"),
    "duplicate": ("Possible duplicates", "سجلات مكررة محتملة"),
    "unlinked": ("Unlinked records", "سجلات غير مربوطة"),
}


def _blank(path):
    return Q(**{f"{path}__isnull": True}) | Q(**{path: ""})


def _dup_phone(qs):
    from apps.core.models import Profile

    others = (Profile.objects.filter(phone=OuterRef("profile__phone")).exclude(phone="")
              .exclude(phone__isnull=True).values("phone").annotate(n=Count("pk")).values("n"))
    return qs.exclude(_blank("profile__phone")).annotate(_dups=Subquery(others[:1])).filter(_dups__gt=1)


def _dup_name(qs):
    from apps.core.models import Profile

    others = (Profile.objects.filter(full_name__iexact=OuterRef("profile__full_name"))
              .exclude(full_name="").exclude(full_name__isnull=True)
              .values("full_name").annotate(n=Count("pk")).values("n"))
    return qs.exclude(_blank("profile__full_name")).annotate(_dups=Subquery(others[:1])).filter(_dups__gt=1)


def _purchase_without_payment(qs):
    from apps.payments.models import Payment

    paid = Exists(Payment.objects.filter(investment=OuterRef("pk"), status="succeeded"))
    return qs.filter(payment_method__in=("card", "crypto", "apple_pay", "google_pay")).annotate(_paid=paid) \
        .filter(_paid=False)


CHECKS: list[Check] = [
    # ---------------------------------------------------------------- missing fields
    Check("investor_no_country", "missing", "investors", "Investors without a residence country",
          "مستثمرون بلا دولة إقامة",
          lambda qs: qs.filter(_blank("kyc__country") & _blank("profile__country")),
          fix_en="Completed by the investor's verification or profile.", fix_ar="تكتمل من التحقق أو الملف الشخصي للمستثمر."),
    Check("investor_no_nationality", "missing", "investors", "Verified investors without a nationality",
          "مستثمرون موثقون بلا جنسية",
          lambda qs: qs.filter(kyc__status="approved").filter(_blank("kyc__nationality")), "high"),
    Check("investor_no_phone", "missing", "investors", "Investors without a phone number", "مستثمرون بلا رقم هاتف",
          lambda qs: qs.filter(_blank("profile__phone")), "low"),
    Check("property_no_project", "missing", "properties", "Properties not linked to a project",
          "عقارات غير مربوطة بمشروع", lambda qs: qs.filter(project__isnull=True), "medium",
          "Link it in Properties → project (DF-02).", "اربطه بالمشروع من العقارات (DF-02)."),
    Check("property_no_developer", "missing", "properties", "Properties not linked to a developer account",
          "عقارات غير مربوطة بحساب مطور", lambda qs: qs.filter(developer_account__isnull=True)),
    Check("property_no_owner", "missing", "properties", "Properties without a linked owner account",
          "عقارات بلا حساب مالك مربوط", lambda qs: qs.filter(owner_links__isnull=True).distinct(), "low"),
    Check("property_no_country", "missing", "properties", "Properties without a country", "عقارات بلا دولة",
          lambda qs: qs.filter(_blank("country")), "high"),
    # C10: both statuses are set by staff — the Control Center never guesses them
    Check("property_no_offering_status", "missing", "properties", "Published properties without an offering status",
          "عقارات منشورة بلا حالة طرح", lambda qs: qs.filter(is_published=True).filter(_blank("offering_status")),
          "medium", "Set it on the property (admin → Properties → offering status).",
          "حدّدها في بيانات العقار (الإدارة ← العقارات ← حالة الطرح)."),
    Check("property_no_construction_status", "missing", "properties",
          "Published properties without a construction status", "عقارات منشورة بلا حالة إنشاء",
          lambda qs: qs.filter(is_published=True).filter(_blank("construction_status")),
          "medium", "Set it on the property (admin → Properties → construction status).",
          "حدّدها في بيانات العقار (الإدارة ← العقارات ← حالة الإنشاء)."),
    Check("document_no_expiry", "missing", "documents", "Archived documents without an expiry date",
          "مستندات مؤرشفة بلا تاريخ انتهاء", lambda qs: qs.filter(expires_on__isnull=True).exclude(origin_id__contains="@v"), "low"),
    Check("ticket_no_owner", "missing", "tickets", "Open support requests without an owner",
          "طلبات دعم مفتوحة بلا مسؤول",
          lambda qs: qs.exclude(status__in=("resolved", "closed")).filter(assignee__isnull=True)),
    Check("fx_missing", "missing", "payments", "Non-USD payments without an exchange rate",
          "مدفوعات بغير الدولار بلا سعر صرف",
          lambda qs: qs.filter(status="succeeded").exclude(currency__iexact="usd").filter(fx_rate__isnull=True), "high"),
    # ---------------------------------------------------------------- duplicates
    Check("investor_dup_phone", "duplicate", "investors", "Investors whose phone number is on another account",
          "مستثمرون رقم هاتفهم مسجل في حساب آخر", _dup_phone, "medium",
          "Review whether they are the same person before merging anything.",
          "راجع إن كانت لنفس الشخص قبل أي دمج."),
    Check("investor_dup_name", "duplicate", "investors", "Investors whose full name matches another account",
          "مستثمرون يطابق اسمهم الكامل حساباً آخر", _dup_name, "low"),
    Check("payment_dup_event", "duplicate", "gateway_events", "Duplicate gateway notifications",
          "إشعارات بوابة دفع مكررة", lambda qs: qs.filter(is_duplicate=True), "low"),
    # ---------------------------------------------------------------- unlinked
    Check("payment_unlinked", "unlinked", "payments", "Successful payments not linked to a purchase, top-up or installment",
          "مدفوعات ناجحة غير مربوطة بشراء أو شحن أو قسط",
          lambda qs: qs.filter(status="succeeded", investment__isnull=True, deposit__isnull=True,
                               installment_payment__isnull=True), "high"),
    Check("purchase_no_payment", "unlinked", "purchases", "Card / crypto purchases without a successful payment",
          "مشتريات بالبطاقة أو العملات الرقمية بلا دفعة ناجحة", _purchase_without_payment, "high"),
    Check("entry_no_source", "unlinked", "wallet_entries", "Wallet entries not linked to the operation that created them",
          "قيود محافظ غير مربوطة بالعملية التي أنشأتها", lambda qs: qs.filter(source_type=""), "medium",
          "Older entries are linked by the backfill; new ones are linked automatically (DF-03).",
          "القيود القديمة تُربط بالترحيل، والجديدة تُربط تلقائياً (DF-03)."),
    Check("deposit_no_account", "unlinked", "deposits", "Bank top-ups not linked to a platform bank account",
          "شحنات بنكية غير مربوطة بحساب بنكي للمنصة",
          lambda qs: qs.filter(payment_method="bank", platform_account__isnull=True)),
    Check("withdrawal_no_account", "unlinked", "withdrawals", "Executed bank withdrawals without the platform account paid from",
          "سحوبات بنكية منفذة بلا حساب المنصة المدفوع منه",
          lambda qs: qs.filter(status="completed", method="bank", platform_account__isnull=True)),
    Check("withdrawal_no_reference", "unlinked", "withdrawals", "Executed withdrawals without a transfer reference",
          "سحوبات منفذة بلا مرجع تحويل",
          lambda qs: qs.filter(status="completed").filter(_blank("payout_reference")), "high"),
    Check("certificate_unlinked", "unlinked", "certificates", "Certificates not linked to a property or to the transaction",
          "شهادات غير مربوطة بالعقار أو بالعملية",
          lambda qs: qs.filter(Q(property__isnull=True) | Q(investment__isnull=True, transfer__isnull=True))),
    Check("property_project_developer", "unlinked", "properties",
          "Properties whose developer account is not the developer of their project",
          "عقارات حساب مطورها ليس مطور مشروعها",
          lambda qs: qs.filter(project__developer__isnull=False).filter(
              Q(developer_account__isnull=True) | ~Q(developer_account_id=F("project__developer_id"))), "high",
          "Link the property to its project's developer account, or move it to the right project.",
          "اربط العقار بحساب مطور مشروعه، أو انقله إلى المشروع الصحيح."),
    Check("investment_no_certificate", "unlinked", "pending_certificates", "Completed investments without a certificate",
          "استثمارات مكتملة بلا شهادة", lambda qs: qs, "medium"),
]
BY_CODE = {c.code: c for c in CHECKS}


def apply_check(ds, qs, code):
    """`dq=<code>` on a dataset list: only the records that fail the check (none for a mismatch)."""
    c = BY_CODE.get(str(code))
    if c is None or c.dataset != ds.key:
        return qs.none()
    return c.apply(qs)


def run(grant, include_test=False):
    """Every check: how many records fail it, out of how many in its source (None = no data)."""
    out = []
    for c in CHECKS:
        ds = ds_base.get(c.dataset)
        base = {"include_test": include_test}
        total = ds_base.query(ds, dict(base, page_size=1), grant)["total"]
        failing = ds_base.query(ds, dict(base, dq=c.code, page_size=1), grant)["total"] if total else None
        out.append({
            "code": c.code, "group": c.group, "group_en": GROUPS[c.group][0], "group_ar": GROUPS[c.group][1],
            "en": c.en, "ar": c.ar, "severity": c.severity, "fix_en": c.fix_en, "fix_ar": c.fix_ar,
            "dataset": ds.key, "dataset_en": ds.en, "dataset_ar": ds.ar, "module": ds.module,
            "records": total, "failing": failing, "available": bool(total),
            "pct": round(100 * failing / total, 1) if total else None,
            "drill": {"dataset": ds.key, "params": dict(base, dq=c.code)},
        })
    return out
