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
from django.db.models.functions import Lower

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
    # M14-C2 (impact on reports): the dataset columns the check is about — every library report
    # and KPI that shows, groups or filters by one of them is affected by a fix — and the reports,
    # KPIs or screens a fix changes in other ways (a link, a duplicate counted twice).
    fields: tuple = ()
    also: tuple = ()
    # The records the check applies to (verified investors, published properties, non-USD payments …):
    # what it is measured over — "X of Y fail" — and, when there are none, it is not measurable
    # rather than passing (M14-C3). None = every record of the list.
    scope: Callable | None = None

    def population(self, qs):
        return self.scope(qs) if self.scope else qs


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


def _dup_field(field):
    """Records whose `field` (any case) is also on another record of the same list."""
    def apply(qs):
        model = qs.model
        others = (model.objects.annotate(_k=Lower(field)).filter(_k=Lower(OuterRef(field)))
                  .order_by().values("_k").annotate(n=Count("pk")).values("n"))
        return qs.exclude(_blank(field)).annotate(_dups=Subquery(others[:1])).filter(_dups__gt=1)
    return apply


def _purchase_without_payment(qs):
    from apps.payments.models import Payment

    paid = Exists(Payment.objects.filter(investment=OuterRef("pk"), status="succeeded"))
    return qs.annotate(_paid=paid).filter(_paid=False)


def _without_certificate(qs):
    from apps.certificates.models import Certificate

    return qs.annotate(_cert=Exists(Certificate.objects.filter(investment=OuterRef("pk")))).filter(_cert=False)


CHECKS: list[Check] = [
    # ---------------------------------------------------------------- missing fields
    Check("investor_no_country", "missing", "investors", "Investors without a residence country",
          "مستثمرون بلا دولة إقامة",
          lambda qs: qs.filter(_blank("kyc__country") & _blank("profile__country")), "medium",
          "Taken from the investor's identity check or profile — ask the investor to complete it.",
          "تؤخذ من تحقق هوية المستثمر أو ملفه الشخصي — اطلب من المستثمر إكمالها.",
          fields=("residence",), also=("M01-S7",)),
    Check("investor_no_nationality", "missing", "investors", "Verified investors without a nationality",
          "مستثمرون موثقون بلا جنسية", lambda qs: qs.filter(_blank("kyc__nationality")), "high",
          "Read from the identity check — have it completed or corrected there.",
          "تُقرأ من تحقق الهوية — تُستكمل أو تُصحَّح هناك.",
          fields=("nationality",), scope=lambda qs: qs.filter(kyc__status="approved")),
    Check("investor_no_phone", "missing", "investors", "Investors without a phone number", "مستثمرون بلا رقم هاتف",
          lambda qs: qs.filter(_blank("profile__phone")), "low",
          "The investor adds it in their profile.", "يضيفه المستثمر في ملفه الشخصي.", fields=("phone",)),
    Check("property_no_project", "missing", "properties", "Properties not linked to a project",
          "عقارات غير مربوطة بمشروع", lambda qs: qs.filter(project__isnull=True), "medium",
          "Link it on the property's profile (Project, developer & owners).",
          "اربطه من ملف العقار (المشروع والمطور والملاك).", fields=("project",), also=("M05-S3",)),
    Check("property_no_developer", "missing", "properties", "Properties not linked to a developer account",
          "عقارات غير مربوطة بحساب مطور", lambda qs: qs.filter(developer_account__isnull=True), "medium",
          "Link the developer account on the property's profile (Project, developer & owners).",
          "اربط حساب المطور من ملف العقار (المشروع والمطور والملاك).",
          fields=("developer",), also=("R-51", "M01-S8")),
    Check("property_no_owner", "missing", "properties", "Properties without a linked owner account",
          "عقارات بلا حساب مالك مربوط", lambda qs: qs.filter(owner_links__isnull=True).distinct(), "low",
          "Link the owner accounts and their shares on the property's profile (Project, developer & owners).",
          "اربط حسابات الملاك وحصصهم من ملف العقار (المشروع والمطور والملاك).",
          fields=("owners", "owner_names"), also=("R-52", "M05-S5", "M01-S8")),
    Check("property_no_country", "missing", "properties", "Properties without a country", "عقارات بلا دولة",
          lambda qs: qs.filter(_blank("country")), "high",
          "Set it on the property (admin → Properties → country).", "حدّدها في بيانات العقار (الإدارة ← العقارات ← الدولة).",
          fields=("country",), also=("M01-S7",)),
    # C10: both statuses are set by staff — the Control Center never guesses them
    Check("property_no_offering_status", "missing", "properties", "Published properties without an offering status",
          "عقارات منشورة بلا حالة طرح", lambda qs: qs.filter(_blank("offering_status")),
          "medium", "Set it on the property (admin → Properties → offering status).",
          "حدّدها في بيانات العقار (الإدارة ← العقارات ← حالة الطرح).", fields=("offering",),
          scope=lambda qs: qs.filter(is_published=True)),
    Check("property_no_construction_status", "missing", "properties",
          "Published properties without a construction status", "عقارات منشورة بلا حالة إنشاء",
          lambda qs: qs.filter(_blank("construction_status")),
          "medium", "Set it on the property (admin → Properties → construction status).",
          "حدّدها في بيانات العقار (الإدارة ← العقارات ← حالة الإنشاء).", fields=("construction",),
          scope=lambda qs: qs.filter(is_published=True)),
    Check("document_no_expiry", "missing", "documents", "Archived documents without an expiry date",
          "مستندات مؤرشفة بلا تاريخ انتهاء", lambda qs: qs.filter(expires_on__isnull=True), "low",
          "Read from where the document came from (the identity check's validity, a licence's expiry) — "
          "complete it there and the archive takes it on its next pass.",
          "يُقرأ من مصدر المستند (صلاحية تحقق الهوية، تاريخ انتهاء الترخيص) — أكمله هناك "
          "وسيأخذه الأرشيف في مروره التالي.",
          fields=("expires",), also=("K-34",), scope=lambda qs: qs.exclude(origin_id__contains="@v")),
    Check("ticket_no_owner", "missing", "tickets", "Open support requests without an owner",
          "طلبات دعم مفتوحة بلا مسؤول", lambda qs: qs.filter(assignee__isnull=True), "medium",
          "Assign an owner in Support requests.", "عيّن مسؤولاً من طلبات الدعم.",
          fields=("assignee",), scope=lambda qs: qs.exclude(status__in=("resolved", "closed"))),
    Check("fx_missing", "missing", "payments", "Non-USD payments without an exchange rate",
          "مدفوعات بغير الدولار بلا سعر صرف", lambda qs: qs.filter(fx_rate__isnull=True), "high",
          "Enter the rate for the payment's currency and date in Exchange rates.",
          "أدخل سعر عملة الدفعة في تاريخها من أسعار الصرف.",
          fields=("fx_rate", "fx_date"), also=("R-16", "R-32"),
          scope=lambda qs: qs.filter(status="succeeded").exclude(currency__iexact="usd")),
    Check("broker_no_licence", "missing", "brokers", "Approved brokers without a licence number or expiry",
          "وسطاء معتمدون بلا رقم ترخيص أو تاريخ انتهائه",
          lambda qs: qs.filter(_blank("license_number") | Q(license_expiry__isnull=True)), "medium",
          "The broker gives both with the licence application — ask the broker to complete it.",
          "يقدّمهما الوسيط مع طلب الترخيص — اطلب من الوسيط إكماله.",
          fields=("license", "license_expiry"), also=("K-34",), scope=lambda qs: qs.filter(status="approved")),
    Check("lp_no_payout", "missing", "lps", "Approved liquidity providers without a payout bank account or wallet",
          "مزودو سيولة معتمدون بلا حساب بنكي أو محفظة للصرف",
          lambda qs: qs.filter(_blank("bank_name") & _blank("bank_iban") & _blank("bank_account_number")
                               & _blank("crypto_wallet_address")), "medium",
          "The provider adds a payout bank account or wallet in their account.",
          "يضيف المزود حساباً بنكياً أو محفظة للصرف في حسابه.",
          fields=("bank", "bank_iban", "bank_number", "crypto_wallet"), scope=lambda qs: qs.filter(status="approved")),
    Check("developer_no_country", "missing", "developers", "Developer accounts without a country",
          "حسابات مطورين بلا دولة", lambda qs: qs.filter(_blank("country")), "low",
          "The account adds it in its company profile.", "يضيفها الحساب في ملف شركته.", fields=("country",)),
    Check("owner_no_country", "missing", "owners", "Owner accounts without a country",
          "حسابات ملاك بلا دولة", lambda qs: qs.filter(_blank("country")), "low",
          "The account adds it in its company profile.", "يضيفها الحساب في ملف شركته.", fields=("country",)),
    Check("installment_paid_no_date", "missing", "installments", "Paid installments without a payment date",
          "أقساط مدفوعة بلا تاريخ دفع", lambda qs: qs.filter(paid_at__isnull=True), "high",
          "Paying an installment dates it — one marked paid without a date was changed outside the payment; "
          "check its payment.",
          "دفع القسط يسجّل تاريخه — القسط المعلَّم مدفوعاً بلا تاريخ عُدِّل خارج عملية الدفع؛ راجع دفعته.",
          fields=("paid_at",), also=("R-60",), scope=lambda qs: qs.filter(status="paid")),
    # ---------------------------------------------------------------- duplicates
    Check("investor_dup_phone", "duplicate", "investors", "Investors whose phone number is on another account",
          "مستثمرون رقم هاتفهم مسجل في حساب آخر", _dup_phone, "medium",
          "Review whether they are the same person before merging anything.",
          "راجع إن كانت لنفس الشخص قبل أي دمج.", also=("K-01", "R-01"),
          scope=lambda qs: qs.exclude(_blank("profile__phone"))),
    Check("investor_dup_name", "duplicate", "investors", "Investors whose full name matches another account",
          "مستثمرون يطابق اسمهم الكامل حساباً آخر", _dup_name, "low",
          "Names repeat — review whether it is the same person; nothing is merged automatically.",
          "الأسماء تتكرر — راجع إن كان نفس الشخص؛ لا يُدمج شيء تلقائياً.", also=("K-01", "R-01"),
          scope=lambda qs: qs.exclude(_blank("profile__full_name"))),
    Check("payment_dup_event", "duplicate", "gateway_events", "Duplicate gateway notifications",
          "إشعارات بوابة دفع مكررة", lambda qs: qs.filter(is_duplicate=True), "low",
          "Nothing to correct — a repeated notification is kept for the record and never booked twice.",
          "لا شيء يُصحَّح — الإشعار المكرر يُحفظ للسجل ولا يُقيَّد مرتين أبداً.", also=("R-32",)),
    Check("lp_dup_registration", "duplicate", "lps",
          "Liquidity providers whose company registration number is on another provider",
          "مزودو سيولة رقم سجل شركتهم مسجل لمزود آخر", _dup_field("business_registration_number"), "medium",
          "Review whether it is the same company before approving or paying either.",
          "راجع إن كانت نفس الشركة قبل اعتماد أي منهما أو الصرف له.", fields=("registration_no",),
          scope=lambda qs: qs.exclude(_blank("business_registration_number"))),
    Check("developer_dup_company", "duplicate", "developers", "Developer accounts whose company name matches another",
          "حسابات مطورين يطابق اسم شركتها حساباً آخر", _dup_field("company_name"), "low",
          "Review whether it is the same company — its properties should be linked to one account.",
          "راجع إن كانت نفس الشركة — يجب أن تُربط عقاراتها بحساب واحد.", fields=("company",),
          scope=lambda qs: qs.exclude(_blank("company_name"))),
    Check("owner_dup_company", "duplicate", "owners", "Owner accounts whose company name matches another",
          "حسابات ملاك يطابق اسم شركتها حساباً آخر", _dup_field("company_name"), "low",
          "Review whether it is the same company — its properties should be linked to one account.",
          "راجع إن كانت نفس الشركة — يجب أن تُربط عقاراتها بحساب واحد.", fields=("company",),
          scope=lambda qs: qs.exclude(_blank("company_name"))),
    # ---------------------------------------------------------------- unlinked
    Check("payment_unlinked", "unlinked", "payments", "Successful payments not linked to a purchase, top-up or installment",
          "مدفوعات ناجحة غير مربوطة بشراء أو شحن أو قسط",
          lambda qs: qs.filter(investment__isnull=True, deposit__isnull=True, installment_payment__isnull=True), "high",
          "Resolve it from its exception in the Exceptions list — reconciliation opens one naming the payer and property.",
          "عالجها من استثنائها في قائمة الاستثناءات — المطابقة تفتح استثناءً يسمّي الدافع والعقار.",
          fields=("purchase", "deposit", "plan"), also=("R-32", "R-33", "K-29"),
          scope=lambda qs: qs.filter(status="succeeded")),
    Check("purchase_no_payment", "unlinked", "purchases", "Completed card / crypto purchases without a successful payment",
          "مشتريات مكتملة بالبطاقة أو العملات الرقمية بلا دفعة ناجحة", _purchase_without_payment, "high",
          "Find its charge at the gateway: a successful charge is linked by its notification; a purchase completed "
          "without one must be reviewed.",
          "ابحث عن عمليتها لدى بوابة الدفع: العملية الناجحة تُربط بإشعارها، والشراء المكتمل بدونها يجب مراجعته.",
          also=("K-07", "R-11", "R-15", "R-32"),
          scope=lambda qs: qs.filter(payment_status="completed",
                                     payment_method__in=("card", "crypto", "apple_pay", "google_pay"))),
    Check("entry_no_source", "unlinked", "wallet_entries", "Wallet entries not linked to the operation that created them",
          "قيود محافظ غير مربوطة بالعملية التي أنشأتها", lambda qs: qs.filter(source_type=""), "medium",
          "Older entries are linked by the backfill; new ones are linked automatically (DF-03).",
          "القيود القديمة تُربط بالترحيل، والجديدة تُربط تلقائياً (DF-03).", fields=("source", "linked"), also=("R-54", "R-07")),
    Check("deposit_no_account", "unlinked", "deposits", "Bank top-ups not linked to a platform bank account",
          "شحنات بنكية غير مربوطة بحساب بنكي للمنصة", lambda qs: qs.filter(platform_account__isnull=True), "medium",
          "Record the platform account the money arrived in when confirming the top-up (Approvals), or set a "
          "default deposit account in Platform bank accounts.",
          "سجّل حساب المنصة الذي وصل إليه المبلغ عند تأكيد الشحن (الموافقات)، أو حدّد حساب إيداع افتراضياً "
          "في حسابات المنصة البنكية.",
          fields=("account",), also=("R-31", "R-35"), scope=lambda qs: qs.filter(payment_method="bank")),
    Check("withdrawal_no_account", "unlinked", "withdrawals", "Executed bank withdrawals without the platform account paid from",
          "سحوبات بنكية منفذة بلا حساب المنصة المدفوع منه", lambda qs: qs.filter(platform_account__isnull=True), "medium",
          "Record the platform account it was paid from when paying the withdrawal (Approvals), or set a default "
          "payout account in Platform bank accounts.",
          "سجّل حساب المنصة الذي دُفع منه عند صرف السحب (الموافقات)، أو حدّد حساب صرف افتراضياً في حسابات المنصة البنكية.",
          fields=("platform_account",), also=("R-31", "R-35"),
          scope=lambda qs: qs.filter(status="completed", method="bank")),
    Check("withdrawal_no_reference", "unlinked", "withdrawals", "Executed withdrawals without a transfer reference",
          "سحوبات منفذة بلا مرجع تحويل", lambda qs: qs.filter(_blank("payout_reference")), "high",
          "Record the bank or gateway transfer reference when paying the withdrawal; an older one can be "
          "completed in admin → Withdrawals.",
          "سجّل مرجع التحويل البنكي أو مرجع البوابة عند صرف السحب؛ ويمكن إكمال القديم من الإدارة ← السحوبات.",
          fields=("payout_ref",), also=("R-31",), scope=lambda qs: qs.filter(status="completed")),
    Check("certificate_unlinked", "unlinked", "certificates", "Certificates not linked to a property or to the transaction",
          "شهادات غير مربوطة بالعقار أو بالعملية",
          lambda qs: qs.filter(Q(property__isnull=True) | Q(investment__isnull=True, transfer__isnull=True)), "medium",
          "Every certificate the platform issues carries its property and its purchase or transfer — one without "
          "them came from outside that flow; check it.",
          "كل شهادة تصدرها المنصة تحمل عقارها وعملية الشراء أو التحويل — الشهادة التي تخلو منها جاءت من خارج "
          "هذا المسار؛ راجعها.",
          fields=("property", "purchase", "transfer"), also=("R-43",)),
    Check("property_project_developer", "unlinked", "properties",
          "Properties whose developer account is not the developer of their project",
          "عقارات حساب مطورها ليس مطور مشروعها",
          lambda qs: qs.filter(Q(developer_account__isnull=True) | ~Q(developer_account_id=F("project__developer_id"))),
          "high", "Link the property to its project's developer account, or move it to the right project.",
          "اربط العقار بحساب مطور مشروعه، أو انقله إلى المشروع الصحيح.", fields=("project", "developer"),
          also=("R-51", "M01-S8"), scope=lambda qs: qs.filter(project__developer__isnull=False)),
    Check("investment_no_certificate", "unlinked", "purchases", "Completed purchases without a certificate",
          "عمليات شراء مكتملة بلا شهادة", _without_certificate, "medium",
          "Issued automatically once the payment is confirmed; older purchases get theirs from the certificate "
          "catch-up (issue_missing_certificates) once their units are on the blockchain.",
          "تصدر تلقائياً بمجرد تأكيد الدفع؛ وتحصل المشتريات الأقدم على شهاداتها من استكمال الشهادات "
          "(issue_missing_certificates) بعد إصدار وحداتها على البلوكشين.",
          also=("R-43", "K-35", "M11-S6"),
          scope=lambda qs: qs.filter(payment_status="completed", refunded_at__isnull=True)),
    Check("deal_no_settlement", "unlinked", "secondary_deals", "Completed market deals without a settlement record",
          "صفقات سوق مكتملة بلا سجل تسوية", lambda qs: qs.filter(_blank("settlement_tx_hash")), "high",
          "Settling a deal records its blockchain transaction, or marks it settled off the blockchain — a completed "
          "deal with neither did not go through settlement; check it.",
          "تسوية الصفقة تسجّل معاملتها على البلوكشين أو تعلّمها مسوّاة خارجه — الصفقة المكتملة بلا أيٍّ منهما "
          "لم تمر بالتسوية؛ راجعها.",
          fields=("tx",), scope=lambda qs: qs.filter(status="completed")),
    Check("lp_deal_no_settlement", "unlinked", "lp_deals", "Completed liquidity-provider deals without a settlement record",
          "صفقات مزودي سيولة مكتملة بلا سجل تسوية", lambda qs: qs.filter(_blank("settlement_tx_hash")), "high",
          "Settling a deal records its blockchain transaction, or marks it settled off the blockchain — a completed "
          "deal with neither did not go through settlement; check it.",
          "تسوية الصفقة تسجّل معاملتها على البلوكشين أو تعلّمها مسوّاة خارجه — الصفقة المكتملة بلا أيٍّ منهما "
          "لم تمر بالتسوية؛ راجعها.",
          fields=("tx",), scope=lambda qs: qs.filter(status="completed")),
    Check("commission_paid_unlinked", "unlinked", "commissions",
          "Paid broker commissions not linked to the payout that paid them",
          "عمولات وسطاء مدفوعة غير مربوطة بالصرف الذي دفعها",
          lambda qs: qs.filter(paid_via_withdrawal__isnull=True).filter(_blank("payout_reference")), "medium",
          "Record how it was paid through a commission payout approval: the broker withdrawal that paid it, or the "
          "reference of a payment made outside the wallet.",
          "سجّل طريقة دفعها عبر موافقة صرف العمولات: سحب الوسيط الذي دفعها، أو مرجع دفعة تمت خارج المحفظة.",
          fields=("payout", "transfer_ref"), scope=lambda qs: qs.filter(status="paid", is_legacy=False)),
]
BY_CODE = {c.code: c for c in CHECKS}


def _section_columns(ds, s) -> set:
    cols = set(s.columns or [c.key for c in ds.columns if c.default])
    cols |= set(s.group_by or ())
    cols |= {m[2] for m in (s.measures or ()) if len(m) > 2 and m[2]}
    params = s.params if isinstance(s.params, dict) else {}
    cols |= set((params.get("filters") or {}).keys())
    return cols


def impact(c: Check) -> list:
    """Where a fix of this check changes figures: library reports and KPIs that show, group or filter
    by the check's columns, plus those named in `also` — each with its name in both languages."""
    from . import kpis, reports

    ds = ds_base.get(c.dataset)
    codes = []
    if c.fields:
        for r in reports.LIBRARY:
            if any(s.dataset == c.dataset and _section_columns(ds, s) & set(c.fields) for s in r.sections):
                codes.append(r.code)
        for k in kpis.KPIS:
            specs = [k.num, k.den, k.extra] + [p[2] for p in k.plus]
            for sp in specs:
                if sp is None or sp.dataset != c.dataset:
                    continue
                used = {sp.column, k.breakdown if sp is k.num else None} | set((sp.params.get("filters") or {}).keys())
                if used & set(c.fields):
                    codes.append(k.code)
                    break
    for code in c.also:
        if code not in codes:
            codes.append(code)
    out = []
    for code in codes:
        if code in reports.BY_CODE:
            r = reports.BY_CODE[code]
            out.append({"code": code, "kind": "report", "en": r.en, "ar": r.ar})
        elif code in kpis.BY_CODE:
            k = kpis.BY_CODE[code]
            out.append({"code": code, "kind": "kpi", "en": k.en, "ar": k.ar})
        else:   # a screen of the panel
            en, ar = SCREENS[code]
            out.append({"code": code, "kind": "screen", "en": en, "ar": ar})
    return out


# The screens a check names in `also` (as in the panel's menu).
SCREENS = {
    "M01-S7": ("Geographic distribution", "التوزيع الجغرافي"),
    "M01-S8": ("Concentration indicators", "مؤشرات التركز"),
    "M05-S3": ("Project profile", "ملف المشروع"),
    "M05-S5": ("Owner profile", "ملف المالك"),
    "M11-S6": ("Certificates follow-up list", "قائمة متابعة الشهادات"),
}


def apply_check(ds, qs, code):
    """`dq=<code>` on a dataset list: only the records that fail the check (none for a mismatch)."""
    c = BY_CODE.get(str(code))
    if c is None or c.dataset != ds.key:
        return qs.none()
    return c.apply(c.population(qs))


def _previous(include_test, before=None):
    """The latest recorded run (same live/test choice) — the figure a correction is measured from."""
    from .models import QualityRun

    qs = QualityRun.objects.filter(include_test=include_test)
    if before is not None:
        qs = qs.filter(at__lt=before)
    return qs.order_by("-at").first()


def run(grant, include_test=False):
    """Every check: how many records fail it, out of how many in its source (None = no data), the
    reports a fix changes, and the count at the last recorded run (what corrections have changed)."""
    prev = _previous(include_test)
    before = {r.code: r for r in prev.results.all()} if prev else {}
    out = []
    for c in CHECKS:
        ds = ds_base.get(c.dataset)
        base = {"include_test": include_test}
        # measured over the records the check applies to; the failing ones are exactly what `dq` opens
        total = c.population(ds_base.apply_filters(ds, ds.queryset(), base, grant)).count()
        failing = ds_base.query(ds, dict(base, dq=c.code, page_size=1), grant)["total"] if total else None
        out.append({
            "code": c.code, "group": c.group, "group_en": GROUPS[c.group][0], "group_ar": GROUPS[c.group][1],
            "en": c.en, "ar": c.ar, "severity": c.severity, "fix_en": c.fix_en, "fix_ar": c.fix_ar,
            "dataset": ds.key, "dataset_en": ds.en, "dataset_ar": ds.ar, "module": ds.module,
            "records": total, "failing": failing, "available": bool(total),
            "pct": round(100 * failing / total, 1) if total else None,
            "drill": {"dataset": ds.key, "params": dict(base, dq=c.code)},
            "fields": list(c.fields), "affects": impact(c),
            "previous": ({"at": prev.at, "failing": before[c.code].failing, "records": before[c.code].records}
                         if prev and c.code in before else None),
        })
    return out


def summarize(checks) -> dict:
    failing = [c for c in checks if c["available"] and c["failing"]]
    measurable = [c for c in checks if c["available"]]
    passing = len(measurable) - len(failing)
    return {"checks": len(checks), "passing": passing, "failing": len(failing),
            "unavailable": len(checks) - len(measurable), "records_to_fix": sum(c["failing"] for c in failing),
            "score": round(100 * passing / len(measurable)) if measurable else None}


def system_grant():
    from .permissions import GENERAL_MANAGER_LEVELS, Grant

    from apps.registers.access import ALL as ALL_REGISTERS

    return Grant(None, "general_manager", "System", "النظام", GENERAL_MANAGER_LEVELS,
                 {k: list(v) for k, v in ALL_REGISTERS.items()})


def record(*, kind="daily", user=None, include_test=False, grant=None):
    """Keep the checks as they stand now (daily, and when staff re-run them) — M14-C2."""
    from django.db import transaction
    from django.utils import timezone

    from .models import QualityResult, QualityRun

    checks = run(grant or system_grant(), include_test=include_test)
    with transaction.atomic():
        r = QualityRun.objects.create(at=timezone.now(), kind=kind, run_by=user, include_test=include_test,
                                      summary=summarize(checks))
        QualityResult.objects.bulk_create([
            QualityResult(run=r, code=c["code"], group=c["group"], dataset=c["dataset"], severity=c["severity"],
                          records=c["records"] if c["available"] else None, failing=c["failing"])
            for c in checks])
    return r, checks


# --------------------------------------------------------------------------- #
# The daily run: a job like the daily snapshot, so it shows in the jobs list and a failure there
# never stops the other scheduled work.
# --------------------------------------------------------------------------- #
from .jobs import enqueue, handler  # noqa: E402
from .schedules import RECURRING  # noqa: E402


@handler("quality")
def _job(job):
    r, checks = record(kind="daily")
    job.row_count = len(checks)
    job.result = {"run_id": str(r.pk), "summary": r.summary}


def _due(now):
    from .models import ControlJob, QualityRun

    if now.hour == 0 and now.minute < 10:
        return False   # after the daily snapshot
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if QualityRun.objects.filter(kind="daily", at__gte=start).exists():
        return False
    return not ControlJob.objects.filter(kind="quality", created_at__gte=start,
                                         status__in=("queued", "running")).exists()


RECURRING.append(("daily_quality", _due,
                  lambda now: enqueue("quality", title="Daily data-quality check", start_now=False)))
