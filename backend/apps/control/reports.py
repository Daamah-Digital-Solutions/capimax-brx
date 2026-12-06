"""
M13 — the reports library (R-01 … R-50), custom report templates and scheduled reports.

A report is one or more *sections*; a section is a dataset view (columns, filters, sort) or a
grouped view (group-by + measures) of the same datasets every screen uses (P-02), so a report
always matches the records it lists (AT-7). Reports about one party / property / provider
("statements") take a subject and pin every section to it. Composite management reports
(R-48 / R-49) are made of KPIs; R-50 is the funding pack (M16).
"""
from __future__ import annotations

import copy
import datetime as dt
import io
from dataclasses import dataclass, field, replace
from typing import Callable

from django.utils import timezone

from . import kpis
from .datasets import base as ds_base
from .exports import (PDF_MAX_ROWS, PLATFORM, pdf_label, pdf_raw, period_text, ExportError, _header, _label, _PDF_WEIGHT, collect,
                      export_grant)
from .permissions import grant_for

CATEGORIES = {
    "investors": ("Investors", "المستثمرون"),
    "properties": ("Properties & offering", "العقارات والطرح"),
    "sales": ("Sales & collection", "المبيعات والتحصيل"),
    "markets": ("Secondary market & liquidity", "السوق الثانوي والسيولة"),
    "finance": ("Finance", "المالية"),
    "brokers": ("Brokers & partners", "الوسطاء والشركاء"),
    "ownership": ("Digital ownership", "الملكية الرقمية"),
    "compliance": ("Compliance & audit", "الامتثال والتدقيق"),
    "management": ("Management & funding", "الإدارة والتمويل"),
}

# A statement's subject: entity → (profile dataset, how to read the subject's ids)
SUBJECTS = {
    "investor": ("investors", "Investor", "المستثمر"),
    "property": ("properties", "Property", "العقار"),
    "lp": ("lps", "Liquidity provider", "مزود السيولة"),
    "broker": ("brokers", "Broker", "الوسيط"),
}


@dataclass(frozen=True)
class Section:
    dataset: str
    en: str = ""
    ar: str = ""
    columns: tuple | None = None          # None → the dataset's default columns
    params: dict | Callable = field(default_factory=dict)   # filters / sort; callable(today) for rolling dates
    group_by: tuple | None = None
    measures: tuple | None = None         # ((as, fn, column, unit, en, ar), …)
    pin: Callable | None = None           # subject object → {path: value}
    use_period: bool = True               # the report period applies to this section's dataset date


@dataclass(frozen=True)
class Report:
    code: str
    category: str
    en: str
    ar: str
    desc_en: str
    desc_ar: str
    sections: tuple = ()
    subject: str | None = None            # "investor" | "property" | "lp" | "broker"
    kpi_codes: tuple = ()                 # composite KPI reports
    screen: str | None = None             # composite dashboard screen(s)
    kind: str = "table"                   # table | statement | kpis | pack


C = lambda *cols: tuple(cols)  # noqa: E731
MONEY, COUNT = "money", "count"
DONE = {"status": ["completed"]}


def _from_today(today):
    return {"filters": {"outstanding": True, "due": {"from": today.isoformat()}}}


LIBRARY: list[Report] = [
    # ------------------------------------------------------------ investors (8)
    Report("R-01", "investors", "Comprehensive investors register", "السجل الشامل للمستثمرين",
           "Every investor with identity, verification, activity and balances.",
           "كل مستثمر مع الهوية والتحقق والنشاط والأرصدة.",
           (Section("investors", columns=C("ref", "name", "email", "phone", "residence", "nationality", "joined", "kyc",
                                           "kyc_approved", "broker", "source", "properties", "purchases", "invested",
                                           "units", "balance", "reserved", "last_login"), use_period=False),)),
    Report("R-02", "investors", "Investors by country & nationality", "المستثمرون حسب الدولة والجنسية",
           "Investors and their investment grouped by residence country and nationality.",
           "المستثمرون واستثماراتهم مجمعة حسب دولة الإقامة والجنسية.",
           (Section("investors", group_by=("residence", "nationality"), use_period=False,
                    measures=(("n", "count", None, COUNT, "Investors", "المستثمرون"),
                              ("v", "sum", "invested", MONEY, "Invested (USD)", "المستثمر (دولار)"))),)),
    Report("R-03", "investors", "Verification & activation path", "مسار التحقق والتفعيل",
           "Registration, verification and first purchase of each investor registered in the period.",
           "التسجيل والتحقق وأول شراء لكل مستثمر مسجل خلال الفترة.",
           (Section("investors", columns=C("ref", "name", "email", "joined", "kyc", "kyc_approved", "purchases",
                                           "invested", "balance")),
            Section("investors", "By verification status", "حسب حالة التحقق", group_by=("kyc",),
                    measures=(("n", "count", None, COUNT, "Investors", "المستثمرون"),)))),
    Report("R-04", "investors", "Current unit holders", "حملة الوحدات حالياً",
           "Investors holding units now, with units held and amount invested.",
           "المستثمرون الذين يملكون وحدات الآن مع الوحدات والمبلغ المستثمر.",
           (Section("investors", columns=C("ref", "name", "email", "residence", "properties", "units", "invested",
                                           "balance"), params={"filters": {"holder": True}, "sort": "-units"},
                    use_period=False),)),
    Report("R-05", "investors", "Inactive investors", "المستثمرون غير النشطين",
           "Investors with no sign-in and no purchase in the last 90 days.",
           "المستثمرون الذين لم يسجلوا دخولاً ولم يشتروا خلال آخر 90 يوماً.",
           (Section("investors", columns=C("ref", "name", "email", "joined", "last_login", "purchases", "invested",
                                           "units", "balance"),
                    params={"filters": {"inactive": True}, "sort": "last_login"}, use_period=False),)),
    Report("R-06", "investors", "Top investors", "أكبر المستثمرين",
           "Investors ranked by the value of their primary purchases.",
           "المستثمرون مرتبون حسب قيمة مشترياتهم الأولية.",
           (Section("investors", columns=C("ref", "name", "email", "residence", "properties", "purchases", "invested",
                                           "units"), params={"filters": {"buyer": True}, "sort": "-invested"},
                    use_period=False),)),
    Report("R-07", "investors", "Individual investor statement", "كشف حساب مستثمر",
           "Everything one investor did: purchases, installments, holdings, wallet, withdrawals, certificates.",
           "كل ما قام به مستثمر واحد: المشتريات والأقساط والملكية والمحفظة والسحوبات والشهادات.",
           (Section("purchases", "Purchases", "المشتريات", pin=lambda u: {"user_id": u.pk}),
            Section("installments", "Installments", "الأقساط", pin=lambda u: {"plan__investor_id": u.pk}),
            Section("holdings", "Units held", "الوحدات المملوكة", pin=lambda u: {"wallet__user_id": u.pk},
                    use_period=False),
            Section("wallet_entries", "Wallet movements", "حركة المحفظة", pin=lambda u: {"balance__user_id": u.pk}),
            Section("withdrawals", "Withdrawals", "السحوبات", pin=lambda u: {"user_id": u.pk}),
            Section("distribution_payouts", "Returns", "العوائد", pin=lambda u: {"user_id": u.pk}),
            Section("certificates", "Certificates", "الشهادات", pin=lambda u: {"user_id": u.pk})),
           subject="investor", kind="statement"),
    Report("R-08", "investors", "Registrations by referral source", "التسجيلات حسب مصدر الإحالة",
           "Investors registered in the period by source (broker code or direct), with what they invested.",
           "المستثمرون المسجلون خلال الفترة حسب المصدر (كود وسيط أو مباشر) وما استثمروه.",
           (Section("investors", group_by=("source",),
                    measures=(("n", "count", None, COUNT, "Investors", "المستثمرون"),
                              ("v", "sum", "invested", MONEY, "Invested (USD)", "المستثمر (دولار)"))),)),
    # ------------------------------------------------------------ properties (6)
    Report("R-09", "properties", "Property portfolio", "محفظة العقارات",
           "Every property with value, offering, units sold and holders.",
           "كل عقار مع القيمة والطرح والوحدات المباعة والحملة.",
           (Section("properties", columns=C("ref", "name", "country", "city", "project", "developer", "model",
                                            "construction", "offering", "value", "price", "supply", "sold",
                                            "remaining", "sales", "buyers", "holders", "expected_yield"),
                    use_period=False),)),
    Report("R-10", "properties", "Offering status & construction status", "حالة الطرح وحالة الإنشاء",
           "Properties grouped by offering status and construction status.", "العقارات مجمعة حسب حالة الطرح والإنشاء.",
           (Section("properties", group_by=("offering", "construction"), use_period=False,
                    measures=(("n", "count", None, COUNT, "Properties", "العقارات"),
                              ("v", "sum", "value", MONEY, "Approved value (USD)", "القيمة المعتمدة (دولار)"))),)),
    Report("R-11", "properties", "Sales by property", "المبيعات حسب العقار",
           "Completed primary sales of each property in the period.", "المبيعات الأولية المكتملة لكل عقار خلال الفترة.",
           (Section("purchases", group_by=("property",), params={"filters": {"status": ["completed"], "primary": True}},
                    measures=(("v", "sum", "value", MONEY, "Sales (USD)", "المبيعات (دولار)"),
                              ("u", "sum", "units", COUNT, "Units", "الوحدات"),
                              ("b", "distinct", "investor", COUNT, "Buyers", "المشترون"),
                              ("n", "count", None, COUNT, "Purchases", "عمليات الشراء"))),)),
    Report("R-12", "properties", "Buyers statement per property", "كشف المشترين لكل عقار",
           "Every buyer of one property with units, value, paid and remaining.",
           "كل مشترٍ لعقار واحد مع الوحدات والقيمة والمدفوع والمتبقي.",
           (Section("purchases", "Purchases", "المشتريات", columns=C(
               "ref", "date", "investor", "channel", "units", "unit_price", "value", "fees", "paid", "remaining",
               "status"), params={"filters": {"status": ["completed"]}}, pin=lambda p: {"property_id": p.pk}),
            Section("holdings", "Current holders", "الحملة الحاليون", pin=lambda p: {"property_id": p.slug},
                    use_period=False)),
           subject="property", kind="statement"),
    Report("R-13", "properties", "Price & valuation history", "سجل الأسعار والتقييم",
           "Every unit-price change with its effective date and offering phase.",
           "كل تغيير في سعر الوحدة مع تاريخ سريانه ومرحلة الطرح.", (Section("prices"),)),
    Report("R-14", "properties", "Expected vs realised yield", "العائد المتوقع مقابل المحقق",
           "Rent collected and distributed per period, with expected and realised yield.",
           "الإيجار المحصل والموزع لكل فترة مع العائد المتوقع والمحقق.",
           (Section("rent_periods", columns=C("property", "period", "start", "end", "collected", "expenses",
                                              "distributed", "remaining", "expected_yield", "realised_yield")),)),
    # ------------------------------------------------------------ sales & collection (6)
    Report("R-15", "sales", "Daily & monthly primary sales", "المبيعات الأولية اليومية والشهرية",
           "Completed primary sales per day and per month in the period.", "المبيعات الأولية المكتملة يومياً وشهرياً خلال الفترة.",
           (Section("purchases", "By day", "يومياً", group_by=("period:day",),
                    params={"filters": {"status": ["completed"], "primary": True}},
                    measures=(("v", "sum", "value", MONEY, "Sales (USD)", "المبيعات (دولار)"),
                              ("u", "sum", "units", COUNT, "Units", "الوحدات"),
                              ("n", "count", None, COUNT, "Purchases", "عمليات الشراء"))),
            Section("purchases", "By month", "شهرياً", group_by=("period:month",),
                    params={"filters": {"status": ["completed"], "primary": True}},
                    measures=(("v", "sum", "value", MONEY, "Sales (USD)", "المبيعات (دولار)"),
                              ("u", "sum", "units", COUNT, "Units", "الوحدات"),
                              ("n", "count", None, COUNT, "Purchases", "عمليات الشراء"))))),
    Report("R-16", "sales", "Collection by payment method", "التحصيل حسب طريقة الدفع",
           "Confirmed card and crypto payments in the period by provider and purpose.",
           "مدفوعات البطاقات والعملات الرقمية المؤكدة خلال الفترة حسب المزود والغرض.",
           (Section("payments", group_by=("provider", "purpose"), params={"filters": {"status": ["succeeded"]}},
                    measures=(("v", "sum", "amount", MONEY, "Collected (USD)", "المحصّل (دولار)"),
                              ("n", "count", None, COUNT, "Payments", "المدفوعات"))),
            Section("deposits", "Wallet deposits by method", "إيداعات المحفظة حسب الطريقة", group_by=("method",),
                    params={"filters": {"status": ["completed"]}},
                    measures=(("v", "sum", "amount", MONEY, "Deposited (USD)", "المودع (دولار)"),
                              ("n", "count", None, COUNT, "Deposits", "الإيداعات"))))),
    Report("R-17", "sales", "Installments due", "الأقساط المستحقة",
           "Installments due in the period that are not paid yet.", "الأقساط المستحقة خلال الفترة وغير المسددة.",
           (Section("installments", columns=C("ref", "investor", "property", "plan", "sequence", "due", "amount",
                                              "status", "days_overdue"),
                    params={"filters": {"outstanding": True}, "sort": "due"}),)),
    Report("R-18", "sales", "Arrears ageing", "أعمار المتأخرات",
           "Overdue installments by how long they are late.", "الأقساط المتأخرة حسب مدة التأخير.",
           (Section("installments", group_by=("aging",), params={"filters": {"overdue": True}}, use_period=False,
                    measures=(("v", "sum", "amount", MONEY, "Overdue (USD)", "المتأخر (دولار)"),
                              ("n", "count", None, COUNT, "Installments", "الأقساط"),
                              ("i", "distinct", "investor", COUNT, "Investors", "المستثمرون"))),
            Section("installments", "Overdue installments", "الأقساط المتأخرة", use_period=False,
                    columns=C("ref", "investor", "property", "due", "amount", "days_overdue", "aging"),
                    params={"filters": {"overdue": True}, "sort": "-days_overdue"}))),
    Report("R-19", "sales", "Defaults & forfeitures", "التعثر والمصادرة",
           "Installment plans that defaulted or were cancelled.", "خطط التقسيط المتعثرة أو الملغاة.",
           (Section("installment_plans", params={"filters": {"status": ["defaulted", "cancelled"]}}),)),
    Report("R-20", "sales", "Expected collection for coming months", "التحصيل المتوقع للأشهر القادمة",
           "Unpaid installments falling due from today, by month.", "الأقساط غير المسددة المستحقة من اليوم، شهرياً.",
           (Section("installments", group_by=("period:month",), params=_from_today, use_period=False,
                    measures=(("v", "sum", "amount", MONEY, "Expected (USD)", "المتوقع (دولار)"),
                              ("n", "count", None, COUNT, "Installments", "الأقساط"))),)),
    # ------------------------------------------------------------ secondary market & liquidity (6)
    Report("R-21", "markets", "Secondary deals", "صفقات السوق الثانوي",
           "Every secondary-market offer and deal with value, fees and settlement.",
           "كل عروض وصفقات السوق الثانوي مع القيمة والرسوم والتسوية.", (Section("secondary_deals"),)),
    Report("R-22", "markets", "Open offers & their age", "العروض المفتوحة وأعمارها",
           "Offers still listed, oldest first.", "العروض التي ما زالت معروضة، الأقدم أولاً.",
           (Section("secondary_deals", columns=C("ref", "listed", "seller", "property", "units", "unit_price", "value",
                                                 "age_days"),
                    params={"filters": {"status": ["listed"]}, "sort": "-age_days"}, use_period=False),)),
    Report("R-23", "markets", "Partial exit", "الخروج الجزئي",
           "Sales of installment positions (all or part of a plan) on the secondary market.",
           "بيع مراكز التقسيط (كل الخطة أو جزء منها) في السوق الثانوي.",
           (Section("secondary_deals", params={"filters": {"plan": True}}),)),
    Report("R-24", "markets", "LP transactions", "عمليات مزودي السيولة",
           "Deposits, withdrawals and settlements of liquidity providers.", "إيداعات وسحوبات وتسويات مزودي السيولة.",
           (Section("lp_transactions"),)),
    Report("R-25", "markets", "Provider account statement", "كشف حساب مزود السيولة",
           "One liquidity provider: money movements, deals and positions.", "مزود سيولة واحد: حركة الأموال والصفقات والمراكز.",
           (Section("lp_transactions", "Account movements", "حركة الحساب", pin=lambda o: {"lp_id": o.pk}),
            Section("lp_deals", "Deals", "الصفقات", pin=lambda o: {"lp_id": o.pk}),
            Section("lp_positions", "Positions", "المراكز", pin=lambda o: {"lp_id": o.pk}, use_period=False)),
           subject="lp", kind="statement"),
    Report("R-26", "markets", "Available & committed liquidity", "السيولة المتاحة والملتزم بها",
           "Each provider's committed amount and available balance now.", "المبلغ الملتزم به والرصيد المتاح لكل مزود الآن.",
           (Section("lps", columns=C("ref", "company", "status", "committed", "balance", "deposited", "withdrawn",
                                     "earnings"), params={"sort": "-balance"}, use_period=False),)),
    # ------------------------------------------------------------ finance (9)
    Report("R-27", "finance", "Client money balances", "أرصدة أموال العملاء",
           "Every client wallet with available and reserved balance now.", "كل محفظة عميل مع الرصيد المتاح والمحجوز الآن.",
           (Section("wallets", columns=C("party", "role", "balance", "reserved", "available"),
                    params={"filters": {"nonzero": True}, "sort": "-available"}, use_period=False),)),
    Report("R-28", "finance", "Platform revenue by source", "إيرادات المنصة حسب المصدر",
           "Platform revenue in the period by the operation that earned it.", "إيرادات المنصة خلال الفترة حسب العملية.",
           (Section("platform_ledger", group_by=("category",), params={"filters": {"book": ["revenue"]}},
                    measures=(("v", "sum", "amount", MONEY, "Revenue (USD)", "الإيرادات (دولار)"),
                              ("n", "count", None, COUNT, "Entries", "القيود"))),)),
    Report("R-29", "finance", "Deposits", "الإيداعات", "Every wallet deposit in the period.", "كل إيداعات المحافظ خلال الفترة.",
           (Section("deposits"),)),
    Report("R-30", "finance", "Withdrawals", "السحوبات", "Every withdrawal in the period with the account used.",
           "كل السحوبات خلال الفترة مع الحساب المستخدم.", (Section("withdrawals"),)),
    Report("R-31", "finance", "Bank reconciliation", "المطابقة البنكية",
           "Bank statement lines and what they were matched to.", "حركات كشف الحساب البنكي وما طوبقت معه.",
           (Section("statement_lines"),
            Section("recon_runs", "Reconciliation runs", "عمليات المطابقة"))),
    Report("R-32", "finance", "Gateway reconciliation", "مطابقة بوابات الدفع",
           "Every Stripe and NOWPayments notification, duplicates and reversals.",
           "كل إشعارات Stripe وNOWPayments والمكرر والمعكوس منها.", (Section("gateway_events"),)),
    Report("R-33", "finance", "Pending differences", "الفروقات المعلقة",
           "Reconciliation exceptions still open, with owner and age.", "استثناءات المطابقة المفتوحة مع المسؤول والعمر.",
           (Section("exceptions", params={"filters": {"open_only": True}}, use_period=False),)),
    Report("R-34", "finance", "Fees collected", "الرسوم المحصلة",
           "Platform fees by month and source.", "رسوم المنصة شهرياً وحسب المصدر.",
           (Section("platform_ledger", group_by=("period:month", "category"), params={"filters": {"book": ["revenue"]}},
                    measures=(("v", "sum", "amount", MONEY, "Fees (USD)", "الرسوم (دولار)"),)),)),
    Report("R-35", "finance", "Statements by legal entity", "القوائم حسب الكيان القانوني",
           "Money in each book (revenue, client money, payables) per legal entity in the period.",
           "الأموال في كل دفتر (الإيرادات وأموال العملاء والمستحقات) لكل كيان قانوني خلال الفترة.",
           (Section("platform_ledger", group_by=("entity", "book"),
                    measures=(("v", "sum", "amount", MONEY, "Net (USD)", "الصافي (دولار)"),
                              ("n", "count", None, COUNT, "Entries", "القيود"))),)),
    # ------------------------------------------------------------ brokers (4)
    Report("R-36", "brokers", "Referrals", "الإحالات", "Investors referred by brokers and what they invested.",
           "المستثمرون المحالون من الوسطاء وما استثمروه.", (Section("referrals"),)),
    Report("R-37", "brokers", "Commissions accrued & paid", "العمولات المستحقة والمدفوعة",
           "Every commission with its status, approval and payout.", "كل عمولة مع حالتها واعتمادها وصرفها.",
           (Section("commissions"),
            Section("commissions", "By status", "حسب الحالة", group_by=("status",),
                    measures=(("v", "sum", "commission", MONEY, "Commission (USD)", "العمولة (دولار)"),
                              ("p", "sum", "paid_amount", MONEY, "Paid (USD)", "المدفوع (دولار)"),
                              ("n", "count", None, COUNT, "Commissions", "العمولات"))))),
    Report("R-38", "brokers", "Referral channel performance", "أداء قنوات الإحالة",
           "Each broker's referred investors, their investment and the commission earned.",
           "المستثمرون المحالون من كل وسيط واستثماراتهم والعمولة المستحقة.",
           (Section("referrals", group_by=("broker",),
                    measures=(("n", "count", None, COUNT, "Investors", "المستثمرون"),
                              ("v", "sum", "invested", MONEY, "Invested (USD)", "المستثمر (دولار)"),
                              ("c", "sum", "commission", MONEY, "Commission (USD)", "العمولة (دولار)"))),)),
    Report("R-39", "brokers", "Individual broker statement", "كشف حساب وسيط",
           "One broker: referrals, commissions and payouts.", "وسيط واحد: الإحالات والعمولات والصرف.",
           (Section("referrals", "Referred investors", "المستثمرون المحالون", pin=lambda b: {"referred_by_broker_id": b.pk},
                    use_period=False),
            Section("commissions", "Commissions", "العمولات", pin=lambda b: {"broker_id": b.pk}),
            Section("withdrawals", "Payouts", "المدفوعات", pin=lambda b: {"user_id": b.user_id})),
           subject="broker", kind="statement"),
    # ------------------------------------------------------------ digital ownership (4)
    Report("R-40", "ownership", "Smart contracts register", "سجل العقود الذكية",
           "Every property contract on the blockchain with network, standard and verification.",
           "كل عقد ذكي للعقارات على البلوكتشين مع الشبكة والمعيار والتحقق.", (Section("contracts", use_period=False),)),
    Report("R-41", "ownership", "Blockchain transactions", "معاملات البلوكتشين",
           "Every on-chain transaction of client wallets.", "كل معاملات محافظ العملاء على البلوكتشين.",
           (Section("chain_txs"),)),
    Report("R-42", "ownership", "Holdings reconciliation", "مطابقة الملكية",
           "Differences between the ownership record and the blockchain, and the runs that checked them.",
           "الفروقات بين سجل الملكية والبلوكتشين وعمليات المطابقة التي فحصتها.",
           (Section("exceptions", params={"filters": {"kind": ["ownership_diff"]}}, use_period=False),
            Section("recon_runs", "On-chain reconciliation runs", "عمليات مطابقة البلوكتشين",
                    params={"filters": {"kind": ["onchain"]}}))),
    Report("R-43", "ownership", "Certificates issued & pending", "الشهادات الصادرة والمعلقة",
           "Certificates issued in the period, and completed purchases still waiting for one.",
           "الشهادات الصادرة خلال الفترة، وعمليات الشراء المكتملة التي تنتظر شهادة.",
           (Section("certificates", "Issued", "الصادرة"),
            Section("pending_certificates", "Pending", "المعلقة", use_period=False))),
    # ------------------------------------------------------------ compliance & audit (4)
    Report("R-44", "compliance", "Missing & expired documents", "المستندات الناقصة والمنتهية",
           "Documents expired or expiring within 30 days, and verified investors with no document archived.",
           "المستندات المنتهية أو التي تنتهي خلال 30 يوماً، والمستثمرون المتحقق منهم بلا مستندات مؤرشفة.",
           (Section("documents", "Expired or expiring", "منتهية أو قاربت", params={"filters": {"expiring": True}},
                    use_period=False),
            Section("investors", "Verified, no document archived", "متحقق منهم بلا مستند مؤرشف",
                    columns=C("ref", "name", "email", "kyc", "kyc_approved"),
                    params={"filters": {"kyc": ["approved"], "no_documents": True}}, use_period=False))),
    Report("R-45", "compliance", "Documents archive status", "حالة أرشيف المستندات",
           "Archived documents by archive status and party type.", "المستندات المؤرشفة حسب حالة الأرشفة ونوع الطرف.",
           (Section("documents", group_by=("archive", "party_type"), use_period=False,
                    measures=(("n", "count", None, COUNT, "Documents", "المستندات"),)),
            Section("documents", "Documents", "المستندات", use_period=False))),
    Report("R-46", "compliance", "Audit log", "سجل التدقيق", "Who did what and when, with values before and after.",
           "من فعل ماذا ومتى، مع القيم قبل وبعد.", (Section("audit"),)),
    Report("R-47", "compliance", "Sensitive documents access", "الوصول للمستندات الحساسة",
           "Every view and download of identity documents, sensitive data and exports.",
           "كل عرض وتنزيل للمستندات التعريفية والبيانات الحساسة والتصدير.", (Section("access_log"),)),
    # ------------------------------------------------------------ management & funding (3)
    Report("R-48", "management", "Monthly executive report", "التقرير التنفيذي الشهري",
           "The month's key figures: growth, sales, collection, liquidity, revenue and quality.",
           "أهم أرقام الشهر: النمو والمبيعات والتحصيل والسيولة والإيرادات والجودة.",
           kpi_codes=("K-01", "K-04", "K-05", "K-07", "K-08", "K-13", "K-14", "K-15", "K-19", "K-22", "K-25", "K-27",
                      "K-28", "K-30", "K-31", "K-33", "K-35"), kind="kpis"),
    Report("R-49", "management", "Growth KPIs", "مؤشرات النمو",
           "Growth and sales KPIs with their definitions.", "مؤشرات النمو والمبيعات مع تعريفاتها.",
           kpi_codes=("K-01", "K-02", "K-03", "K-04", "K-05", "K-06", "K-07", "K-08", "K-09", "K-10", "K-11", "K-12"),
           kind="kpis"),
    Report("R-50", "management", "Funding & acquisition pack", "حزمة التمويل والاستحواذ",
           "The funding / due-diligence pack (internal and redacted external versions).",
           "حزمة التمويل والفحص النافي للجهالة (نسخة داخلية ونسخة خارجية محجوبة).", kind="pack"),
]

BY_CODE = {r.code: r for r in LIBRARY}


# --------------------------------------------------------------------------- #
# Running
# --------------------------------------------------------------------------- #
class ReportError(Exception):
    pass


def subject_object(report: Report, subject_id):
    if not report.subject:
        return None
    from .api.profiles import _fetch

    ds = ds_base.get(SUBJECTS[report.subject][0])
    obj = _fetch(ds, subject_id) if subject_id else None
    if obj is None:
        raise ReportError(f"Choose the {SUBJECTS[report.subject][1].lower()} for this statement.")
    return obj


def section_params(section: Section, period: dict | None, subject=None, extra: dict | None = None) -> dict:
    raw = section.params(timezone.localdate()) if callable(section.params) else section.params
    params = copy.deepcopy(raw)
    if section.columns:
        params["columns"] = list(section.columns)
    if period and section.use_period:
        params["period"] = dict(period)
    if section.pin and subject is not None:
        params["pin"] = {k: str(v) for k, v in section.pin(subject).items()}
        params["include_test"] = True   # a statement shows the subject's own records
    if extra:
        for k, v in extra.items():
            if k == "filters":
                params.setdefault("filters", {}).update(v)
            else:
                params[k] = v
    if section.group_by:
        params["group_by"] = list(section.group_by)
        params["measures"] = [{"fn": fn, "column": col, "as": name} if col else {"fn": fn, "as": name}
                              for name, fn, col, *_ in section.measures]
    return params


def run_section(section: Section, grant, period, subject=None, page=1, page_size=50, extra=None):
    ds = ds_base.get(section.dataset)
    params = section_params(section, period, subject, extra)
    head = {"dataset": ds.key, "en": section.en or ds.en, "ar": section.ar or ds.ar,
            "grouped": bool(section.group_by), "params": {k: v for k, v in params.items()
                                                          if k not in ("group_by", "measures")}}
    if section.group_by:
        res = ds_base.group(ds, params, grant)
        head.update({"by": res["by"], "groups": res["groups"], "totals": res["totals"],
                     "series": [{"key": m[0], "fn": m[1], "column": m[2], "unit": m[3], "en": m[4], "ar": m[5]}
                                for m in section.measures],
                     "labels": {**res.get("labels", {}),
                                **{b: {k: list(v) for k, v in (ds.col(b).choices or {}).items()}
                                   for b in res["by"] if ds.col(b) is not None and ds.col(b).choices}}})
    else:
        res = ds_base.query(ds, dict(params, page=page, page_size=page_size), grant)
        head.update(res)
    return head


def describe_report(r: Report):
    return {"code": r.code, "category": r.category, "category_en": CATEGORIES[r.category][0],
            "category_ar": CATEGORIES[r.category][1], "en": r.en, "ar": r.ar, "description_en": r.desc_en,
            "description_ar": r.desc_ar, "kind": r.kind, "subject": r.subject,
            "subject_en": SUBJECTS[r.subject][1] if r.subject else None,
            "subject_ar": SUBJECTS[r.subject][2] if r.subject else None,
            "subject_dataset": SUBJECTS[r.subject][0] if r.subject else None,
            "sections": [{"dataset": s.dataset, "en": s.en or ds_base.get(s.dataset).en,
                          "ar": s.ar or ds_base.get(s.dataset).ar, "grouped": bool(s.group_by)} for s in r.sections],
            "kpis": list(r.kpi_codes),
            "uses_period": any(s.use_period and ds_base.get(s.dataset).date_field for s in r.sections) or bool(r.kpi_codes)}


def run(report: Report, grant, period=None, subject_id=None, page=1, page_size=50):
    period = kpis.resolve_period(period) if period else None
    subject = subject_object(report, subject_id)
    out = {"report": describe_report(report), "period": period,
           "subject": {"id": str(subject.pk), "label": str(subject)} if subject is not None else None}
    if report.kind == "kpis":
        p = period or kpis.resolve_period(None)
        out["period"] = p
        out["kpis"] = [kpis.compute(kpis.BY_CODE[c], grant, p, "previous") for c in report.kpi_codes]
        return out
    out["sections"] = [run_section(s, grant, period, subject, page, page_size) for s in report.sections]
    return out


def template_section(config: dict) -> Section:
    """A saved template (report builder) is one section over one dataset."""
    ds = ds_base.get(config["dataset"])
    measures = tuple((m.get("as") or f"m{i}", m.get("fn", "count"), m.get("column"), m.get("unit", ""),
                      m.get("en", ""), m.get("ar", "")) for i, m in enumerate(config.get("measures") or []))
    group_by = tuple(config.get("group_by") or ()) or None
    params = {k: v for k, v in config.items() if k in ("filters", "sort", "q", "pin", "include_test", "where")}
    return Section(ds.key, columns=tuple(config.get("columns") or ()) or None, params=params,
                   group_by=group_by, measures=measures or (("n", "count", None, COUNT, "Records", "السجلات"),)
                   if group_by else None,
                   use_period=bool(ds.date_field))


# --------------------------------------------------------------------------- #
# Files (Excel: one sheet per section · CSV · PDF) — built for the requester's export grant
# --------------------------------------------------------------------------- #
def _group_cols(ds, section: Section, by):
    """The file's columns for a breakdown: the dimensions the figures were actually grouped by
    (`by` — one the reader's role sees masked is dropped, never shown as an empty column), then the
    measures."""
    from .datasets.base import Col

    cols = []
    for b in by:
        if b.startswith("period:"):
            unit = b.split(":", 1)[1].split("@")[0]
            names = {"day": ("Day", "اليوم"), "week": ("Week", "الأسبوع"), "month": ("Month", "الشهر"),
                     "quarter": ("Quarter", "الربع"), "year": ("Year", "السنة")}[unit]
            cols.append((Col(key=b, en=names[0], ar=names[1], type="date"), "raw"))
        elif ds.col(b) is not None:
            cols.append((ds.col(b), "raw"))
    for name, fn, col, unit, en, ar in section.measures:
        typ = {"money": "money", "count": "int"}.get(unit, "number")
        cols.append((Col(key=name, en=en or name, ar=ar or en or name, type=typ, agg="sum"), "raw"))
    return cols


_NAMED = ("month", "quarter", "year")


def _unit(key: str) -> str:
    return key.split(":", 1)[1].split("@")[0]


def bucket_label(key: str, v, lang: str):
    """A month / quarter / year bucket named as such ("November 2026", "Q4 2026") instead of the
    date it starts on ("01 Nov 2026"). Days and weeks stay dates."""
    unit = _unit(key)
    if unit not in _NAMED or v in (None, ""):
        return v
    try:
        d = v if isinstance(v, dt.date) else dt.date.fromisoformat(str(v)[:10])
    except ValueError:
        return v
    ar = lang == "ar"
    if unit == "year":
        return str(d.year)
    if unit == "quarter":
        q = (d.month - 1) // 3 + 1
        return f"الربع {q} من {d.year}" if ar else f"Q{q} {d.year}"
    from apps.reports.doc_lang import MONTHS
    names = MONTHS.get("ar") if ar else None
    return f"{names[d.month - 1]} {d.year}" if names else d.strftime("%B %Y")


def section_rows(section: Section, grant, period, subject, job=None, lang=None):
    """(title_en, title_ar, cols, rows, totals, params) for a file. In a breakdown, the bucket of
    records with no value is named ("Not set") instead of an empty cell."""
    ds = ds_base.get(section.dataset)
    params = section_params(section, period, subject)
    if section.group_by:
        res = ds_base.group(ds, params, grant)
        if not res["by"]:
            raise ExportError("Your role cannot see this breakdown (it groups by data your role sees masked).")
        cols = _group_cols(ds, section, res["by"])
        totals = {k: v for k, v in res["totals"].items()}
        rows = res["groups"]
        if lang:  # files in one language; the funding pack keeps raw values and labels them later
            not_set = "غير محدد" if lang == "ar" else "Not set"
            rows = [{k: (not_set if v in (None, "") and k in res["by"] and not k.startswith("period:") else v)
                     for k, v in r.items()} for r in rows]
            rows = [{k: (bucket_label(k, v, lang) if k.startswith("period:") else v) for k, v in r.items()} for r in rows]
            cols = [(replace(c, type="text") if c.key.startswith("period:") and _unit(c.key) in _NAMED else c, m)
                    for c, m in cols]
        return section.en or ds.en, section.ar or ds.ar, cols, rows, totals, params
    cols, rows, totals, _n = collect(ds, params, grant, job, lang or "en")
    return section.en or ds.en, section.ar or ds.ar, cols, rows, totals, params


def _meta(report_en, report_ar, period, subject, lang):
    ar = lang == "ar"
    L = (lambda en, a: a if ar else en)
    p = period_text(period["from"], period["to"], ar) if period else L("All dates", "كل الفترات")
    rows = [(L("Platform", "المنصة"), PLATFORM), (L("Report", "التقرير"), report_ar if ar else report_en),
            (L("Period", "الفترة"), p)]
    if subject is not None:
        rows.append((L("Subject", "الموضوع"), str(subject)))
    data = (L("Every record of this subject", "كل سجلات صاحب الكشف") if subject is not None
            else L("Live data only (test data excluded)", "بيانات حية فقط (بدون بيانات الاختبار)"))
    rows += [(L("Data", "البيانات"), data),
             (L("Currencies", "العملات"), L("Amounts in USD (reporting currency)", "المبالغ بالدولار الأمريكي")),
             (L("Extracted", "تاريخ الاستخراج"), timezone.localtime().strftime("%Y-%m-%d %H:%M %Z"))]
    return rows


def build_report_file(report: Report | None, user, fmt, lang="en", period=None, subject_id=None,
                      template_config=None, title=None, job=None):
    """Bytes, file name, row count — the whole report (every section, every row)."""
    grant = export_grant(grant_for(user))
    period = kpis.resolve_period(period) if period else None
    if report is not None and report.kind == "kpis":
        return _kpi_pdf_or_xlsx(report, grant, period or kpis.resolve_period(None), fmt, lang, user)
    if report is not None and report.kind == "pack":
        raise ExportError("The funding pack is prepared in Funding & acquisition packs.")
    subject = subject_object(report, subject_id) if report is not None else None
    sections = report.sections if report is not None else (template_section(template_config),)
    name_en = title or (report.en if report else "Custom report")
    name_ar = title or (report.ar if report else "تقرير مخصص")
    parts = [section_rows(s, grant, period, subject, job, lang) for s in sections]
    meta = _meta(name_en, name_ar, period, subject, lang)
    who = f"{user.email} ({grant.role_name_ar if lang == 'ar' else grant.role_name_en})"
    n = sum(len(p[3]) for p in parts)
    if fmt == "xlsx":
        data = _xlsx(parts, meta, lang, who)
    elif fmt == "csv":
        data = _csv(parts, meta, lang, who)
    elif fmt == "pdf":
        data = _pdf(parts, meta, lang, who, name_ar if lang == "ar" else name_en)
    else:
        raise ExportError("Unknown file format.")
    stamp = timezone.localtime().strftime("%Y%m%d-%H%M")
    code = (report.code if report else "custom").lower()
    return data, f"capimax-brx-{code}-{stamp}.{fmt}", n


def _cellv(v, c, lang):
    if c.type == "date" and isinstance(v, str) and "T" in v:
        return v[:10]
    return _label(v, c, lang)


def _xlsx(parts, meta, lang, who):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    wb = Workbook()
    first = wb.active
    first.title = ("ملخص" if lang == "ar" else "Summary")
    ar = lang == "ar"
    bold = Font(bold=True)
    for ws in [first]:
        if ar:
            ws.sheet_view.rightToLeft = True
        ws.append([PLATFORM])
        ws["A1"].font = Font(bold=True, size=14, color="0A2928")
        for k, v in meta[1:]:
            ws.append([k, v])
            ws.cell(row=ws.max_row, column=1).font = bold
        ws.append(["المستخرج" if ar else "Extracted by", who])
        ws.cell(row=ws.max_row, column=1).font = bold
        ws.append([])
        ws.append(["القسم" if ar else "Section", "عدد الصفوف" if ar else "Rows"])
        for t_en, t_ar, _c, rows, _t, _p in parts:
            ws.append([t_ar if ar else t_en, len(rows)])
        ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 34, 60
    head_fill, head_font = PatternFill("solid", fgColor="0A2928"), Font(bold=True, color="FFFFFF")
    used = set()
    for t_en, t_ar, cols, rows, totals, _p in parts:
        name = (t_ar if ar else t_en)[:28]
        while name in used:
            name = name[:26] + "_" + str(len(used))
        used.add(name)
        ws = wb.create_sheet(name)
        if ar:
            ws.sheet_view.rightToLeft = True
        ws.append([_header(c, lang) for c, _m in cols])
        for i in range(1, len(cols) + 1):
            cell = ws.cell(row=1, column=i)
            cell.fill, cell.font = head_fill, head_font
            cell.alignment = Alignment(vertical="center", wrap_text=True)
        for r in rows:
            ws.append([_cellv(r.get(c.key), c, lang) for c, _m in cols])
        if totals:
            ws.append([("الإجمالي" if ar else "Total") if i == 0 and c.key not in totals else
                       (_label(totals.get(c.key), c, lang) if c.key in totals else "") for i, (c, _m) in enumerate(cols)])
            for i in range(1, len(cols) + 1):
                ws.cell(row=ws.max_row, column=i).font = bold
        for i, (c, _m) in enumerate(cols, start=1):
            from openpyxl.utils import get_column_letter

            ws.column_dimensions[get_column_letter(i)].width = max(12, min(40, len(_header(c, lang)) + 6))
            if c.type == "money":
                for row in ws.iter_rows(min_row=2, min_col=i, max_col=i):
                    row[0].number_format = "#,##0.00"
        ws.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _csv(parts, meta, lang, who):
    import csv

    buf = io.StringIO()
    w = csv.writer(buf)
    for k, v in meta:
        w.writerow([k, v])
    w.writerow(["المستخرج" if lang == "ar" else "Extracted by", who])
    for t_en, t_ar, cols, rows, totals, _p in parts:
        w.writerow([])
        w.writerow([t_ar if lang == "ar" else t_en])
        w.writerow([_header(c, lang) for c, _m in cols])
        for r in rows:
            w.writerow([_cellv(r.get(c.key), c, lang) for c, _m in cols])
        if totals:
            w.writerow([("الإجمالي" if lang == "ar" else "Total") if i == 0 and c.key not in totals else
                        totals.get(c.key, "") for i, (c, _m) in enumerate(cols)])
    return buf.getvalue().encode("utf-8-sig")


def _pdf(parts, meta, lang, who, title):
    from apps.reports import brand
    from apps.reports.doc_lang import doc_language

    fmt = {"money": "money", "int": "int", "percent": "pct", "date": "date", "datetime": "date"}
    with doc_language(lang):
        doc = brand.Doc(title=title, ref=brand.doc_ref("CC"), subtitle=PLATFORM)
        from .exports import pdf_summary_fields

        doc.summary(pdf_summary_fields([(k, v) for k, v in meta[2:]], who, lang), cols=3)
        for t_en, t_ar, cols, rows, totals, _p in parts:
            doc.section(t_ar if lang == "ar" else t_en)
            use = cols[:8]
            bcols = [brand.Col(key=c.key, header=_header(c, lang), fmt=fmt.get(c.type, ""), raw=pdf_raw(c),
                               weight=_PDF_WEIGHT.get(c.type, 1.2),
                               align="right" if c.type in ("money", "int", "number", "percent") else "left",
                               wrap=c.type == "text" and c.category != "personal") for c, _m in use]
            shown = [{c.key: (_label(r.get(c.key), c, lang) if pdf_label(c)
                              else _cellv(r.get(c.key), c, lang) if c.type == "date" else r.get(c.key))
                      for c, _m in use} for r in rows[:PDF_MAX_ROWS]]
            from .exports import labelled_totals

            doc.table(bcols, shown, empty="لا توجد سجلات." if lang == "ar" else "No records.",
                      totals=labelled_totals(totals, use, lang))
            if len(rows) > PDF_MAX_ROWS:
                doc.paragraph(f"يعرض الملف أول {PDF_MAX_ROWS} صف من هذا القسم — للصفوف كاملة استخدم Excel."
                              if lang == "ar" else
                              f"This PDF shows the first {PDF_MAX_ROWS} rows of this section — use Excel for all rows.")
            elif len(cols) > 8:
                doc.paragraph(f"يعرض الملف أول 8 أعمدة من {len(cols)} — للأعمدة كاملة استخدم Excel."
                              if lang == "ar" else
                              f"This PDF shows 8 of the {len(cols)} columns — use Excel for every column.")
        return doc.finish()


def _kpi_pdf_or_xlsx(report, grant, period, fmt, lang, user):
    ar = lang == "ar"
    values = [kpis.compute(kpis.BY_CODE[c], grant, period, "previous") for c in report.kpi_codes]
    defs = {c: kpis.definition(kpis.BY_CODE[c]) for c in report.kpi_codes}
    who = f"{user.email} ({grant.role_name_ar if ar else grant.role_name_en})"
    name = report.ar if ar else report.en
    stamp = timezone.localtime().strftime("%Y%m%d-%H%M")
    unit_ar = {"money": "دولار", "percent": "%", "hours": "ساعة", "days": "يوم", "count": ""}
    unit_en = {"money": "USD", "percent": "%", "hours": "h", "days": "days", "count": ""}

    def fmt_v(v, unit):
        if v is None:
            return "—"
        return f"{v} {(unit_ar if ar else unit_en)[unit]}".strip()

    if fmt == "pdf":
        from apps.reports import brand
        from apps.reports.doc_lang import doc_language

        with doc_language(lang):
            doc = brand.Doc(title=name, ref=brand.doc_ref("CC"), subtitle=PLATFORM)
            doc.summary([("الفترة" if ar else "Period", period_text(period['from'], period['to'], ar)),
                         ("المستخرج" if ar else "Extracted by", who),
                         ("تاريخ الاستخراج" if ar else "Extracted",
                          timezone.localtime().strftime("%Y-%m-%d %H:%M"))], cols=3)
            doc.section("المؤشرات" if ar else "Indicators")
            cols = [brand.Col(key="code", header="الرمز" if ar else "Code", weight=0.6),
                    brand.Col(key="name", header="المؤشر" if ar else "Indicator", weight=2.2, wrap=True),
                    brand.Col(key="value", header="القيمة" if ar else "Value", weight=1.2, align="right"),
                    brand.Col(key="prev", header="الفترة السابقة" if ar else "Previous period", weight=1.2, align="right"),
                    brand.Col(key="chg", header="التغير %" if ar else "Change %", weight=0.8, align="right")]
            rows = [{"code": v["code"], "name": v["ar"] if ar else v["en"], "value": fmt_v(v["value"], v["unit"]),
                     "prev": fmt_v((v.get("compare") or {}).get("value"), v["unit"]) if v.get("compare") else "—",
                     "chg": (v.get("compare") or {}).get("change_pct") or "—"} for v in values]
            doc.table(cols, rows)
            doc.section("التعريفات والمصادر" if ar else "Definitions & sources")
            dcols = [brand.Col(key="code", header="الرمز" if ar else "Code", weight=0.6),
                     brand.Col(key="def", header="التعريف" if ar else "Definition", weight=3.0, wrap=True),
                     brand.Col(key="src", header="المصدر" if ar else "Source", weight=1.4, wrap=True)]
            doc.table(dcols, [{"code": c, "def": defs[c]["definition_ar" if ar else "definition_en"],
                               "src": defs[c]["source_ar" if ar else "source_en"]} for c in report.kpi_codes])
            return doc.finish(), f"capimax-brx-{report.code.lower()}-{stamp}.pdf", len(values)
    head = ["الرمز" if ar else "Code", "المؤشر" if ar else "Indicator", "القيمة" if ar else "Value",
            "الوحدة" if ar else "Unit", "الفترة السابقة" if ar else "Previous", "التغير %" if ar else "Change %",
            "التعريف" if ar else "Definition", "طريقة الحساب" if ar else "Method", "المصدر" if ar else "Source"]

    def line(v):
        d = defs[v["code"]]
        return [v["code"], v["ar"] if ar else v["en"], v["value"], v["unit"],
                (v.get("compare") or {}).get("value"), (v.get("compare") or {}).get("change_pct"),
                d["definition_ar" if ar else "definition_en"], d["method_ar" if ar else "method_en"],
                d["source_ar" if ar else "source_en"]]

    if fmt == "csv":
        import csv

        buf = io.StringIO()
        w = csv.writer(buf)
        for row in ([PLATFORM], [name], ["الفترة" if ar else "Period", period_text(period['from'], period['to'], ar)],
                    ["المستخرج" if ar else "Extracted by", who], [], head):
            w.writerow(row)
        for v in values:
            w.writerow(line(v))
        return buf.getvalue().encode("utf-8-sig"), f"capimax-brx-{report.code.lower()}-{stamp}.csv", len(values)
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    ws = wb.active
    ws.title = "المؤشرات" if ar else "KPIs"
    if ar:
        ws.sheet_view.rightToLeft = True
    ws.append([PLATFORM])
    ws.append([name])
    ws.append(["الفترة" if ar else "Period", period_text(period['from'], period['to'], ar)])
    ws.append(["المستخرج" if ar else "Extracted by", who])
    ws.append([])
    ws.append(head)
    for c in ws[ws.max_row]:
        c.font = Font(bold=True)
    for v in values:
        ws.append(line(v))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), f"capimax-brx-{report.code.lower()}-{stamp}.xlsx", len(values)


# --------------------------------------------------------------------------- #
# Scheduled reports (M13-C3)
# --------------------------------------------------------------------------- #
def schedule_period(frequency: str, now=None) -> dict:
    """The period a scheduled run reports on: the last complete day / week / month / quarter."""
    today = timezone.localdate(now) if now else timezone.localdate()
    if frequency == "daily":
        d = today - dt.timedelta(days=1)
        return {"from": d.isoformat(), "to": d.isoformat()}
    if frequency == "weekly":
        end = today - dt.timedelta(days=today.weekday() + 1)
        return {"from": (end - dt.timedelta(days=6)).isoformat(), "to": end.isoformat()}
    if frequency in ("monthly", "month_end"):
        end = today.replace(day=1) - dt.timedelta(days=1)
        return {"from": end.replace(day=1).isoformat(), "to": end.isoformat()}
    q_start_month = 3 * ((today.month - 1) // 3) + 1
    end = today.replace(month=q_start_month, day=1) - dt.timedelta(days=1)
    start_month = 3 * ((end.month - 1) // 3) + 1
    return {"from": end.replace(month=start_month, day=1).isoformat(), "to": end.isoformat()}


def next_run(frequency: str, after=None):
    """Next run time (07:00 local) strictly after `after`."""
    now = timezone.localtime(after) if after else timezone.localtime()
    base = now.replace(hour=7, minute=0, second=0, microsecond=0)
    if frequency == "daily":
        cand = base if base > now else base + dt.timedelta(days=1)
    elif frequency == "weekly":
        days = (7 - now.weekday()) % 7
        cand = base + dt.timedelta(days=days)
        if cand <= now:
            cand += dt.timedelta(days=7)
    elif frequency in ("monthly", "month_end"):
        cand = base.replace(day=1)
        if cand <= now:
            m = cand.month % 12 + 1
            cand = cand.replace(year=cand.year + (cand.month == 12), month=m)
    else:  # quarterly
        q = 3 * ((now.month - 1) // 3) + 1
        cand = base.replace(month=q, day=1)
        while cand <= now:
            m = cand.month + 3
            cand = cand.replace(year=cand.year + (m > 12), month=(m - 1) % 12 + 1)
    return cand


def validate_sections(label: str, sections) -> list[str]:
    """Every column, filter, group and measure named by these sections exists (else listed)."""
    problems = []
    today = timezone.localdate()
    for s in sections:
        ds = ds_base.get(s.dataset)
        keys = {c.key for c in ds.columns}
        fkeys = {f.key for f in ds.filters}
        raw = s.params(today) if callable(s.params) else s.params
        for c in s.columns or ():
            if c not in keys:
                problems.append(f"{label} {s.dataset}: column {c}")
        for f in (raw.get("filters") or {}):
            if f not in fkeys:
                problems.append(f"{label} {s.dataset}: filter {f}")
        srt = (raw.get("sort") or "").lstrip("-")
        if srt and (srt not in keys or not ds.col(srt).sortable):
            problems.append(f"{label} {s.dataset}: sort {srt}")
        for g in s.group_by or ():
            if g.startswith("period:"):
                if not ds.date_field and "@" not in g:
                    problems.append(f"{label} {s.dataset}: period group without a date")
            elif g not in keys or not ds.col(g).sortable:
                problems.append(f"{label} {s.dataset}: group {g}")
        for m in s.measures or ():
            if m[2] and (m[2] not in keys or not ds.col(m[2]).sortable):
                problems.append(f"{label} {s.dataset}: measure {m[2]}")
    return problems


def validate_library() -> list[str]:
    """Every column, filter, group and measure named by a library report exists (else listed)."""
    problems = []
    for r in LIBRARY:
        problems += validate_sections(r.code, r.sections)
        for k in r.kpi_codes:
            if k not in kpis.BY_CODE:
                problems.append(f"{r.code}: KPI {k}")
    return problems


# --------------------------------------------------------------------------- #
# Scheduled-report job + recurring dispatcher (run_control_jobs, every minute)
# --------------------------------------------------------------------------- #
from django.core.files.base import ContentFile  # noqa: E402
from django.db import transaction  # noqa: E402

from .jobs import enqueue, handler, progress  # noqa: E402
from .schedules import RECURRING  # noqa: E402


def recipients_of(schedule):
    """Who receives a scheduled report: the owner, the chosen staff and the listed staff e-mails —
    only people who still have Control Center access and may download (each gets a file built with
    their OWN access, so nobody receives more than their role shows them)."""
    from django.contrib.auth import get_user_model

    from .models import Access

    User = get_user_model()
    users = {}
    if schedule.created_by_id:
        users[schedule.created_by_id] = schedule.created_by
    for u in schedule.notify_users.all():
        users[u.pk] = u
    emails = [str(e).strip().lower() for e in (schedule.recipients or []) if str(e).strip()]
    if emails:
        for u in User.objects.filter(email__in=emails):
            users[u.pk] = u
    out = []
    for u in users.values():
        g = grant_for(u)
        if g is not None and g.level("export") != Access.NONE:
            out.append(u)
    return out


@handler("scheduled_report")
def _scheduled_report_job(job):
    from apps.core.event_emails import send_event_email
    from . import audit
    from .models import AuditLog, ReportSchedule

    p = job.params or {}
    sched = ReportSchedule.objects.select_related("template").get(pk=p["schedule"])
    tpl = sched.template
    period = p.get("period") or schedule_period(sched.frequency)
    progress(job, 5)
    report = BY_CODE.get(tpl.library_code) if tpl.library_code and not tpl.config.get("dataset") else None
    data, name, n = build_report_file(report, job.requested_by, sched.file_format, p.get("lang") or sched.language,
                                      period=period, subject_id=tpl.config.get("subject_id"),
                                      template_config=None if report else tpl.config, title=tpl.name, job=job)
    job.file.save(name, ContentFile(data), save=False)
    job.file_name = name
    job.row_count = n
    emailed = send_event_email(job.requested_by, "control_report_ready",
                               {"report": tpl.name, "period": f"{period['from']} → {period['to']}"})
    job.result = {"schedule": str(sched.pk), "template": str(tpl.pk), "report": tpl.library_code,
                  "format": sched.file_format, "period": period, "rows": n, "emailed": bool(emailed)}
    audit.log_event(AuditLog.Action.EXPORT, target_type="control.report", target_id=str(tpl.pk),
                    target_label=tpl.name, actor=job.requested_by,
                    meta={"format": sched.file_format, "rows": n, "period": period, "scheduled": True,
                          "schedule": str(sched.pk), "job": str(job.pk)})
    ReportSchedule.objects.filter(pk=sched.pk).update(last_run_at=timezone.now())


def enqueue_schedule(s, now=None, start_now=False):
    """One job per recipient (each built with that person's own access). Returns the jobs."""
    period = schedule_period(s.frequency, now)
    jobs = [enqueue("scheduled_report", user=u, title=s.template.name, start_now=start_now,
                    params={"schedule": str(s.pk), "period": period})
            for u in recipients_of(s)]
    if jobs:
        owner_job = next((j for j in jobs if j.requested_by_id == s.created_by_id), jobs[0])
        s.last_job = owner_job
    return jobs


def _schedules_due(now):
    from .models import ReportSchedule

    return ReportSchedule.objects.filter(is_active=True, next_run_at__lte=now).exists()


def _enqueue_due_schedules(now):
    """next_run_at moves forward in the same transaction as the jobs are queued, so a schedule
    fires once even if two workers look at the same minute (rows are locked, others skipped)."""
    from .models import ReportSchedule

    with transaction.atomic():
        due = list(ReportSchedule.objects.select_for_update(skip_locked=True, of=("self",))
                   .select_related("template", "created_by").filter(is_active=True, next_run_at__lte=now))
        for s in due:
            if s.created_by is None or grant_for(s.created_by) is None:
                # The person who set it up lost access: stop it instead of sending data on.
                s.is_active = False
                s.save(update_fields=["is_active"])
                continue
            enqueue_schedule(s, now)
            s.next_run_at = next_run(s.frequency, now)
            s.save(update_fields=["next_run_at", "last_job"])


RECURRING.append(("report_schedules", _schedules_due, _enqueue_due_schedules))
