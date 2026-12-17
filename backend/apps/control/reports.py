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

from django.db.models import Q
from django.utils import timezone

from . import kpis
from .datasets import base as ds_base
from .exports import (PDF_MAX_ROWS, PLATFORM, pdf_label, pdf_raw, period_text, ExportError, _header, _label, _PDF_WEIGHT, collect,
                      export_grant, xl_format, xl_value)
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
    "aftersales": ("After-sales & requests", "ما بعد البيع والطلبات"),
    "registers": ("Costs, technical assets & rights", "التكاليف والأصول التقنية والحقوق"),
}

# A statement's subject: entity → (profile dataset, how to read the subject's ids)
SUBJECTS = {
    "investor": ("investors", "Investor", "المستثمر"),
    "property": ("properties", "Property", "العقار"),
    "lp": ("lps", "Liquidity provider", "مزود السيولة"),
    "broker": ("brokers", "Broker", "الوسيط"),
    "developer": ("developers", "Developer", "المطور"),
    "owner": ("owners", "Owner", "المالك"),
    "wallet": ("wallets", "Wallet", "المحفظة"),
}


PDF_MAX_COLS = 9   # what an A4 page shows legibly; a section may name its own (Section.pdf)

# What each wide list prints on an A4 PDF page (Excel/CSV keep every column): who or what the row is,
# then the figures and statuses the report is read for. A one-subject report leaves out the subject
# itself (it is in the header). Keyed by (report code, section dataset); grouped sections never use it.
PDF_COLUMNS = {
    # the entry's own reference first (DF-01); the record acted on is named by its label
    ("R-46", "audit"): ("ref", "at", "actor", "role", "action", "target_type", "label", "changes", "source"),
    ("R-47", "access_log"): ("ref", "at", "actor", "role", "action", "target_type", "label", "source", "detail"),
    ("R-01", "investors"): ("ref", "name", "email", "residence", "kyc", "joined", "purchases", "invested", "balance"),
    ("R-03", "investors"): ("ref", "name", "email", "joined", "kyc", "first_deposit", "first_purchase", "stage",
                            "invested"),
    ("R-09", "properties"): ("name", "country", "construction", "offering", "value", "supply", "sold", "sales",
                             "holders"),
    ("R-12", "purchases"): ("ref", "date", "investor", "units", "unit_price", "value", "paid", "remaining", "owned"),
    ("R-12", "holdings"): ("ref", "holder", "holder_role", "units", "locked", "value", "pct", "acquired", "status"),
    ("R-14", "rent_periods"): ("property", "period", "collected", "expenses", "distributed", "remaining",
                               "expected_yield", "realised_yield"),
    ("R-19", "installment_plans"): ("ref", "investor", "property", "total", "paid", "outstanding", "overdue",
                                    "next_due", "status"),
    ("R-21", "secondary_deals"): ("ref", "completed", "seller", "buyer", "property", "units", "value", "fees",
                                  "status"),
    ("R-23", "secondary_deals"): ("ref", "completed", "seller", "buyer", "property", "units", "value", "seller_cash",
                                  "seller_units_after"),
    ("R-23", "lp_deals"): ("ref", "completed", "seller", "lp", "property", "units", "unit_price", "value",
                           "seller_units_after"),
    ("R-24", "lp_transactions"): ("ref", "date", "lp", "type", "money_in", "money_out", "status", "source",
                                  "reference"),
    ("R-25", "lp_transactions"): ("ref", "date", "type", "money_in", "money_out", "status", "source", "method",
                                  "reference"),
    ("R-25", "lp_positions"): ("property", "units", "cost", "value", "gain", "status", "bought", "deal"),
    ("R-53", "lp_deals"): ("ref", "listed", "lp", "property", "units", "value", "fee", "lp_share", "status"),
    ("R-29", "deposits"): ("ref", "party", "method", "amount", "currency", "reference", "account", "credited_at",
                           "recon"),
    # a failed withdrawal reads "Nothing moved (failed)" in the reconciliation column
    ("R-30", "withdrawals"): ("ref", "party", "amount", "method", "destination", "platform_account", "processed",
                              "payout_ref", "recon"),
    ("R-27", "lp_transactions"): ("date", "lp", "amount", "currency", "method", "destination", "status"),
    ("R-30", "lp_transactions"): ("date", "lp", "amount", "currency", "method", "destination", "status", "processed",
                                  "reference"),
    ("R-31", "exceptions"): ("ref", "detected", "kind", "subject", "party", "amount", "expected", "actual", "status"),
    ("R-32", "payments"): ("ref", "date", "payer", "provider", "amount", "received", "currency", "status", "recon"),
    ("R-32", "exceptions"): ("ref", "detected", "kind", "subject", "party", "amount", "expected", "actual", "status"),
    ("R-32", "gateway_events"): ("received", "provider", "type", "payment", "amount", "currency", "status",
                                 "duplicate", "handled"),
    ("R-33", "exceptions"): ("ref", "detected", "kind", "party", "property", "amount", "status", "assignee",
                             "age_days"),
    ("R-36", "referrals"): ("broker", "name", "investor", "joined", "kyc", "property_names", "purchases",
                            "invested", "commission"),
    ("R-39", "referrals"): ("name", "investor", "joined", "kyc", "property_names", "purchases", "invested",
                            "commission"),
    ("R-37", "commissions"): ("ref", "date", "broker", "investor", "property", "commission", "remaining",
                              "settlement", "transfer_ref"),
    ("R-39", "commissions"): ("ref", "date", "investor", "property", "commission", "remaining", "settlement",
                              "paid_at", "transfer_ref"),
    ("R-39", "withdrawals"): ("ref", "date", "amount", "currency", "method", "destination", "status", "processed",
                              "payout_ref"),
    ("R-40", "contracts"): ("property", "address", "network", "version", "deployed", "held", "onchain_supply",
                            "state", "audit_ref"),
    ("R-41", "chain_txs"): ("date", "hash", "type", "wallet", "counterparty", "property", "units", "linked", "status"),
    ("R-42", "exceptions"): ("ref", "detected", "kind", "party", "property", "amount", "status", "assignee",
                             "age_days"),
    ("R-44", "developers"): ("company", "country", "status", "kyb", "projects", "properties", "sales", "credited",
                             "wallet_balance"),
    ("R-44", "owners"): ("company", "country", "status", "kyb", "properties", "sales", "credited", "paid_out",
                         "wallet_balance"),
    ("R-44", "lps"): ("company", "country", "status", "kyb", "registered", "balance", "committed", "units",
                      "positions_value"),
    ("R-44", "brokers"): ("name", "email", "status", "code", "rate", "referrals", "commissions", "paid", "applied"),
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
    no_totals: bool = False               # a grand total would add unlike things (e.g. different books)
    period_filter: str | None = None      # a daterange filter that takes the period instead of the dataset date
    pdf: tuple = ()                       # the columns a PDF page has room for (Excel/CSV keep them all);
                                          # empty → the first PDF_MAX_COLS of the section's columns
    live_only: bool = False               # a statement section that reads like the register: test records left
                                          # out even for the subject (a developer's test properties, test buyers)


@dataclass(frozen=True)
class Report:
    code: str
    category: str
    en: str
    ar: str
    desc_en: str
    desc_ar: str
    sections: tuple = ()
    subject: str | None = None            # "investor" | "property" | "lp" | "broker" | "wallet" | …
    kpi_codes: tuple = ()                 # composite KPI reports
    screen: str | None = None             # composite dashboard screen(s)
    kind: str = "table"                   # table | statement | kpis | pack


C = lambda *cols: tuple(cols)  # noqa: E731
MONEY, COUNT = "money", "count"
DONE = {"status": ["completed"]}


def _from_today(today):
    return {"filters": {"outstanding": True, "due": {"from": today.isoformat()}}}


FINANCIAL_KINDS = list(kpis.FINANCIAL_EXCEPTIONS)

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
           "Registration, verification, first deposit and first purchase of each investor registered in the period, "
           "and how many reached each stage.",
           "التسجيل والتحقق وأول إيداع وأول شراء لكل مستثمر مسجل خلال الفترة، وعدد من بلغ كل مرحلة.",
           (Section("investors", columns=C("ref", "name", "email", "joined", "kyc", "kyc_approved", "first_deposit",
                                           "first_purchase", "stage", "purchases", "invested", "balance")),
            Section("investors", "By stage reached", "حسب المرحلة التي بلغها", group_by=("stage",),
                    measures=(("n", "count", None, COUNT, "Investors", "المستثمرون"),)),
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
           # Every row is the same investor (named once in the header), so the PDF spends its columns
           # on the figures: fees, paid and remaining are what a statement is read for.
           (Section("purchases", "Purchases", "المشتريات", pin=lambda u: {"user_id": u.pk},
                    pdf=("ref", "date", "property", "units", "value", "fees", "paid", "remaining", "status")),
            Section("installments", "Installments", "الأقساط", pin=lambda u: {"held_by_id": u.pk},
                    pdf=("ref", "property", "sequence", "due", "amount", "status", "paid_at", "days_overdue")),
            Section("holdings", "Units held", "الوحدات المملوكة", pin=lambda u: {"wallet__user_id": u.pk},
                    use_period=False, pdf=("property", "units", "locked", "value", "pct", "acquired", "status")),
            Section("wallet_entries", "Wallet movements", "حركة المحفظة", pin=lambda u: {"balance__user_id": u.pk},
                    pdf=("ref", "date", "source", "type", "amount", "balance_after", "linked", "property",
                         "counterparty")),
            Section("withdrawals", "Withdrawals", "السحوبات", pin=lambda u: {"user_id": u.pk},
                    pdf=("ref", "date", "amount", "currency", "method", "destination", "status", "processed")),
            Section("distribution_payouts", "Returns", "العوائد", pin=lambda u: {"user_id": u.pk},
                    pdf=("property", "period", "units", "pct", "amount", "credited", "date")),
            Section("certificates", "Certificates", "الشهادات", pin=lambda u: {"user_id": u.pk},
                    pdf=("number", "property", "units", "value", "purchase", "status", "issued"))),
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
           "كل عقار مع القيمة والطرح والوحدات المباعة والحائزين.",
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
           (Section("purchases", group_by=("property",), params={"filters": {"status": ["completed"], "primary": True}}, period_filter="sold_on",
                    measures=(("v", "sum", "value", MONEY, "Sales (USD)", "المبيعات (دولار)"),
                              ("u", "sum", "units", COUNT, "Units", "الوحدات"),
                              ("b", "distinct", "investor", COUNT, "Buyers", "المشترون"),
                              ("n", "count", None, COUNT, "Purchases", "عمليات الشراء"))),)),
    Report("R-12", "properties", "Buyers statement per property", "كشف المشترين لكل عقار",
           "Every buyer of one property with units, value, paid and remaining.",
           "كل مشترٍ لعقار واحد مع الوحدات والقيمة والمدفوع والمتبقي.",
           (Section("purchases", "Purchases", "المشتريات", columns=C(
               "ref", "date", "investor", "channel", "units", "unit_price", "value", "fees", "paid", "remaining",
               "owned", "status"), params={"filters": {"status": ["completed"]}}, pin=lambda p: {"property_id": p.pk}),
            Section("holdings", "Current holders", "الحائزون الحاليون", pin=lambda p: {"held_units_of": p.slug},
                    use_period=False)),
           subject="property", kind="statement"),
    Report("R-13", "properties", "Price & valuation history", "سجل الأسعار والتقييم",
           "Every unit-price change with its effective date and offering phase, every valuation on record, "
           "and the prices units changed hands for on the secondary market.",
           "كل تغيير في سعر الوحدة مع تاريخ سريانه ومرحلة الطرح، وكل تقييم مسجل، وأسعار تداول الوحدات في "
           "السوق الثانوي.",
           (Section("prices"), Section("valuations", "Valuations", "التقييمات"),
            # M04-C6: what units actually changed hands for on the secondary market
            Section("secondary_deals", "Secondary-market prices", "أسعار السوق الثانوي",
                    columns=C("ref", "completed", "property", "units", "unit_price", "value"),
                    params={"filters": {"status": ["completed"]}}, period_filter="completed"))),
    Report("R-14", "properties", "Expected vs realised yield", "العائد المتوقع مقابل المحقق",
           "Rent collected and distributed per period, with expected and realised yield.",
           "الإيجار المحصل والموزع لكل فترة مع العائد المتوقع والمحقق.",
           (Section("rent_periods", columns=C("property", "period", "start", "end", "collected", "expenses",
                                              "distributed", "remaining", "expected_yield", "realised_yield")),)),
    # ------------------------------------------------------------ sales & collection (6)
    Report("R-15", "sales", "Daily & monthly primary sales", "المبيعات الأولية اليومية والشهرية",
           "Completed primary sales per day and per month in the period.", "المبيعات الأولية المكتملة يومياً وشهرياً خلال الفترة.",
           (Section("purchases", "By day", "يومياً", group_by=("period:day@sold_at",),
                    params={"filters": {"status": ["completed"], "primary": True}}, period_filter="sold_on",
                    measures=(("v", "sum", "value", MONEY, "Sales (USD)", "المبيعات (دولار)"),
                              ("u", "sum", "units", COUNT, "Units", "الوحدات"),
                              ("n", "count", None, COUNT, "Purchases", "عمليات الشراء"))),
            Section("purchases", "By month", "شهرياً", group_by=("period:month@sold_at",),
                    params={"filters": {"status": ["completed"], "primary": True}}, period_filter="sold_on",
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
           "كل عروض وصفقات السوق الثانوي مع القيمة والرسوم والتسوية.",
           (Section("secondary_deals", columns=C("ref", "listed", "seller", "buyer", "property", "units", "unit_price",
                                                 "value", "seller_cash", "buyer_fee", "seller_fee", "fees", "status",
                                                 "completed", "time_to_deal", "tx")),)),
    Report("R-22", "markets", "Open offers & their age", "العروض المفتوحة وأعمارها",
           "Offers still listed, oldest first.", "العروض التي ما زالت معروضة، الأقدم أولاً.",
           (Section("secondary_deals", columns=C("ref", "listed", "seller", "property", "units", "unit_price", "value",
                                                 "age_days"),
                    params={"filters": {"status": ["listed"]}, "sort": "-age_days"}, use_period=False),)),
    Report("R-23", "markets", "Partial exit", "الخروج الجزئي",
           "Investors who sold part of their units and kept the rest — on the secondary market (fully paid units or "
           "part of an installment plan) and to liquidity providers — with the units first offered, the units they "
           "held right after the sale, the units they hold today and, for plans, the principal paid and taken over.",
           "المستثمرون الذين باعوا جزءاً من وحداتهم واحتفظوا بالباقي — في السوق الثانوي (وحدات مدفوعة بالكامل أو جزء "
           "من خطة تقسيط) ولمزودي السيولة — مع الوحدات المعروضة أصلاً والوحدات التي بقيت معهم بعد البيع مباشرة "
           "والتي يملكونها اليوم، وللخطط الأصل المسدد والمنتقل.",
           (Section("secondary_deals", "Secondary market", "السوق الثانوي",
                    columns=C("ref", "completed", "seller", "buyer", "property", "units", "unit_price", "value",
                              "seller_cash", "plan", "plan_part", "paid_principal", "assumed_principal",
                              "offered_units", "seller_units_after", "seller_units_now"),
                    params={"filters": {"status": ["completed"], "partial": True}}, period_filter="completed"),
            Section("lp_deals", "Liquidity providers", "مزودو السيولة",
                    columns=C("ref", "completed", "seller", "lp", "property", "units", "unit_price", "value",
                              "seller_units_after", "seller_units_now"),
                    params={"filters": {"status": ["completed"], "partial": True}}, period_filter="completed"))),
    Report("R-24", "markets", "LP transactions", "عمليات مزودي السيولة",
           "Deposits, withdrawals and settlements of liquidity providers.", "إيداعات وسحوبات وتسويات مزودي السيولة.",
           (Section("lp_transactions"),)),
    Report("R-25", "markets", "Provider account statement", "كشف حساب مزود السيولة",
           "One liquidity provider: opening and closing balance, every movement of its account with the record behind "
           "it, the exit requests it bought, what it sold, and its open positions.",
           "مزود سيولة واحد: الرصيد الافتتاحي والختامي، وكل حركة في حسابه مع السجل المصدر لها، وطلبات التخارج التي "
           "اشتراها، وما باعه، ومراكزه المفتوحة.",
           (Section("lp_transactions", "Account movements", "حركة الحساب", pin=lambda o: {"lp_id": o.pk},
                    params={"filters": {"counted": True}, "sort": "date"}),
            Section("lp_deals", "Exit requests it bought", "طلبات التخارج التي اشتراها", pin=lambda o: {"lp_id": o.pk},
                    params={"filters": {"status": ["completed"]}}, period_filter="completed",
                    columns=C("ref", "completed", "seller", "property", "units", "unit_price", "value", "cash", "fee",
                              "lp_share", "tx"),
                    pdf=("ref", "completed", "seller", "property", "units", "unit_price", "value", "lp_share", "tx")),
            Section("lp_deals", "Sold on the liquidity market", "المباع في سوق السيولة",
                    pin=lambda o: {"seller_id": o.user_id}, params={"filters": {"status": ["completed"]}},
                    period_filter="completed",
                    columns=C("ref", "completed", "lp", "property", "units", "unit_price", "value", "cash", "fee", "net",
                              "tx"),
                    pdf=("ref", "completed", "lp", "property", "units", "unit_price", "value", "fee", "tx")),
            Section("secondary_deals", "Sold on the secondary market", "المباع في السوق الثانوي",
                    pin=lambda o: {"seller_id": o.user_id}, params={"filters": {"status": ["completed"]}},
                    period_filter="completed",
                    columns=C("ref", "completed", "buyer", "property", "units", "unit_price", "value", "seller_cash",
                              "seller_fee", "tx"),
                    pdf=("ref", "completed", "buyer", "property", "units", "unit_price", "value", "seller_fee", "tx")),
            Section("secondary_deals", "Bought on the secondary market", "المشترى من السوق الثانوي",
                    pin=lambda o: {"buyer_id": o.user_id}, params={"filters": {"status": ["completed"]}},
                    period_filter="completed",
                    columns=C("ref", "completed", "seller", "property", "units", "unit_price", "value", "seller_cash",
                              "buyer_fee", "tx"),
                    pdf=("ref", "completed", "seller", "property", "units", "unit_price", "value", "buyer_fee", "tx")),
            Section("lp_positions", "Open positions", "المراكز المفتوحة", pin=lambda o: {"lp_id": o.pk},
                    params={"filters": {"open": True}}, use_period=False)),
           subject="lp", kind="statement"),
    Report("R-26", "markets", "Available & committed liquidity", "السيولة المتاحة والملتزم بها",
           "Each provider now: the liquidity it registered, the money available in its account, and the money "
           "committed to the units it holds.",
           "كل مزود الآن: السيولة التي سجلها، والأموال المتاحة في حسابه، والأموال الملتزم بها في الوحدات التي يملكها.",
           (Section("lps", columns=C("ref", "company", "status", "registered", "balance", "committed",
                                     "positions_value", "deposited", "withdrawn"),
                    params={"sort": "-balance"}, use_period=False),)),
    # ------------------------------------------------------------ finance (9)
    Report("R-27", "finance", "Client money balances", "أرصدة أموال العملاء",
           "Every client wallet with available and reserved balance now.", "كل محفظة عميل مع الرصيد المتاح والمحجوز الآن.",
           (Section("wallets", "Investor wallets", "محافظ المستثمرين",
                    columns=C("party", "role", "balance", "reserved", "available"),
                    params={"filters": {"nonzero": True}, "sort": "-available"}, use_period=False),
            # as K-27 counts them: liquidity providers' money is client money too
            Section("lps", "Liquidity providers' balances", "أرصدة مزودي السيولة",
                    columns=C("ref", "company", "email", "balance"), params={"sort": "-balance"}, use_period=False),
            Section("lp_transactions", "Liquidity providers' withdrawals not paid yet",
                    "سحوبات مزودي السيولة غير المدفوعة", params={"filters": {"held": True}}, use_period=False))),
    Report("R-28", "finance", "Platform revenue by source", "إيرادات المنصة حسب المصدر",
           "Platform revenue in the period by the operation that earned it.", "إيرادات المنصة خلال الفترة حسب العملية.",
           (Section("platform_ledger", group_by=("category",), params={"filters": {"book": ["revenue"]}},
                    measures=(("v", "sum", "amount", MONEY, "Revenue (USD)", "الإيرادات (دولار)"),
                              ("n", "count", None, COUNT, "Entries", "القيود"))),)),
    Report("R-29", "finance", "Deposits", "الإيداعات", "Every wallet deposit in the period.", "كل إيداعات المحافظ خلال الفترة.",
           (Section("deposits"),)),
    Report("R-30", "finance", "Withdrawals", "السحوبات",
           "Every withdrawal in the period with the account it was sent to, the platform account it left from, the "
           "bank reference and the reconciliation result — clients' and liquidity providers'.",
           "كل السحوبات خلال الفترة مع الحساب المرسل إليه وحساب المنصة الذي خرج منه والمرجع البنكي ونتيجة المطابقة — "
           "للعملاء ولمزودي السيولة.",
           (Section("withdrawals", "Clients' withdrawals", "سحوبات العملاء"),
            Section("lp_transactions", "Liquidity providers' withdrawals", "سحوبات مزودي السيولة",
                    params={"filters": {"type": ["withdrawal"]}}))),
    Report("R-31", "finance", "Bank reconciliation", "المطابقة البنكية",
           "Bank statement lines and what they were matched to.", "حركات كشف الحساب البنكي وما طوبقت معه.",
           (Section("statement_lines"),
            Section("exceptions", "Platform transfers missing from the statement", "تحويلات المنصة غير الموجودة في الكشف",
                    params={"filters": {"kind": ["bank_missing", "bank_no_account"], "open_only": True,
                                        "still_present": True}}, use_period=False),
            Section("recon_runs", "Bank reconciliation runs", "عمليات المطابقة البنكية",
                    params={"filters": {"kind": ["bank"]}}))),
    Report("R-32", "finance", "Gateway reconciliation", "مطابقة بوابات الدفع",
           "Every gateway payment with what arrived and its reconciliation result, the open gateway differences, "
           "and every Stripe and NOWPayments notification (repeats and reversals included).",
           "كل دفعة عبر البوابات مع ما وصل منها ونتيجة مطابقتها، والفروقات المفتوحة للبوابات، وكل إشعارات Stripe "
           "وNOWPayments (بما فيها المكرر والمعكوس).",
           (Section("payments", "Payments and their reconciliation", "المدفوعات ونتيجة مطابقتها"),
            Section("exceptions", "Open gateway differences", "فروقات البوابات المفتوحة",
                    params={"filters": {"kind": ["unlinked_payment", "duplicate_event", "reversed_payment",
                                                 "amount_mismatch", "unhandled_event", "double_charge"],
                                        "open_only": True, "still_present": True}}, use_period=False),
            Section("gateway_events", "Gateway notifications", "إشعارات البوابات"))),
    Report("R-33", "finance", "Pending differences", "الفروقات المعلقة",
           "Financial reconciliation exceptions still open and still found by the last check (as the "
           "'Unreconciled differences' figure counts them), with owner and age.",
           "استثناءات المطابقة المالية المفتوحة التي ما زال آخر فحص يجدها (كما يحسبها رقم «فروقات غير مطابقة»)، "
           "مع المسؤول والعمر.",
           (Section("exceptions", params={"filters": {"open_only": True, "still_present": True,
                                                      "kind": FINANCIAL_KINDS}}, use_period=False),)),
    Report("R-34", "finance", "Fees collected", "الرسوم المحصلة",
           "Platform fees by month and source.", "رسوم المنصة شهرياً وحسب المصدر.",
           (Section("platform_ledger", group_by=("period:month", "category"), params={"filters": {"book": ["revenue"]}},
                    measures=(("v", "sum", "amount", MONEY, "Fees (USD)", "الرسوم (دولار)"),)),)),
    Report("R-35", "finance", "Statements by legal entity", "القوائم حسب الكيان القانوني",
           "Money in each book (revenue, client money, payables) in the period by legal entity, country, original "
           "currency and operation type.",
           "الأموال في كل دفتر (الإيرادات وأموال العملاء والمستحقات) خلال الفترة حسب الكيان القانوني والدولة والعملة "
           "الأصلية ونوع العملية.",
           (Section("platform_ledger", "By legal entity", "حسب الكيان القانوني", group_by=("entity", "book"),
                    no_totals=True, measures=(("v", "sum", "amount", MONEY, "Net (USD)", "الصافي (دولار)"),
                                              ("n", "count", None, COUNT, "Entries", "القيود"))),
            Section("platform_ledger", "By country", "حسب الدولة", group_by=("country", "book"), no_totals=True,
                    measures=(("v", "sum", "amount", MONEY, "Net (USD)", "الصافي (دولار)"),
                              ("n", "count", None, COUNT, "Entries", "القيود"))),
            Section("platform_ledger", "By original currency", "حسب العملة الأصلية", group_by=("currency", "book"),
                    no_totals=True, measures=(("v", "sum", "amount", MONEY, "Net (USD)", "الصافي (دولار)"),
                                              ("n", "count", None, COUNT, "Entries", "القيود"))),
            Section("platform_ledger", "By operation type", "حسب نوع العملية", group_by=("category", "book"),
                    no_totals=True, measures=(("v", "sum", "amount", MONEY, "Net (USD)", "الصافي (دولار)"),
                                              ("n", "count", None, COUNT, "Entries", "القيود"))))),
    # ------------------------------------------------------------ brokers (4)
    Report("R-36", "brokers", "Referrals", "الإحالات",
           "Investors referred by brokers and what they invested; properties brought by brokers and what they sold.",
           "المستثمرون المحالون من الوسطاء وما استثمروه، والعقارات التي قدّمها الوسطاء وما بيع منها.",
           (Section("referrals", "Referred investors", "المستثمرون المحالون"),
            Section("broker_leads", "Referred properties", "العقارات المحالة", columns=("broker", "name", "status", "property", "date", "units_sold", "sales"),
                    params={"filters": {"kind": ["property"]}}))),
    Report("R-37", "brokers", "Commissions accrued & paid", "العمولات المستحقة والمدفوعة",
           "Every commission with its status, approval and payout.", "كل عمولة مع حالتها واعتمادها وصرفها.",
           (Section("commissions"),
            Section("commissions", "By status", "حسب الحالة", group_by=("status",),
                    measures=(("v", "sum", "commission", MONEY, "Commission (USD)", "العمولة (دولار)"),
                              ("p", "sum", "paid_amount", MONEY, "Paid out (USD)", "المصروف (دولار)"),
                              ("r", "sum", "remaining", MONEY, "Not paid yet (USD)", "لم يُصرف بعد (دولار)"),
                              ("n", "count", None, COUNT, "Commissions", "العمولات"))))),
    Report("R-38", "brokers", "Referral channel performance", "أداء قنوات الإحالة",
           "Each broker's referred investors, their investment and the commission earned.",
           "المستثمرون المحالون من كل وسيط واستثماراتهم والعمولة المستحقة.",
           (Section("referrals", group_by=("broker",),
                    measures=(("n", "count", None, COUNT, "Investors", "المستثمرون"),
                              ("v", "sum", "invested", MONEY, "Invested (USD)", "المستثمر (دولار)"),
                              ("c", "sum", "commission", MONEY, "Commission (USD)", "العمولة (دولار)"))),
            # M06-D: the total report for all brokers — what each was paid and still has owed
            Section("commissions", "Commissions by broker", "العمولات حسب الوسيط", group_by=("broker",),
                    measures=(("c", "sum", "commission", MONEY, "Commission (USD)", "العمولة (دولار)"),
                              ("p", "sum", "paid_amount", MONEY, "Paid out (USD)", "المصروف (دولار)"),
                              ("r", "sum", "remaining", MONEY, "Not paid yet (USD)", "لم يُصرف بعد (دولار)"))))),
    Report("R-39", "brokers", "Individual broker statement", "كشف حساب وسيط",
           "One broker: referrals, commissions and payouts.", "وسيط واحد: الإحالات والعمولات والصرف.",
           (Section("referrals", "Referred investors", "المستثمرون المحالون", pin=lambda b: {"referred_by_broker_id": b.pk},
                    use_period=False),
            Section("broker_leads", "Referred properties", "العقارات المحالة",
                    columns=("name", "status", "property", "date", "units_sold", "sales"),
                    params={"filters": {"kind": ["property"]}}, pin=lambda b: {"broker_id": b.pk}, use_period=False),
            Section("commissions", "Commissions", "العمولات", pin=lambda b: {"broker_id": b.pk}),
            # M06-C4: accrued → approved → paid, with what remains at each stage
            Section("commissions", "Commissions by stage", "العمولات حسب المرحلة", group_by=("status",),
                    pin=lambda b: {"broker_id": b.pk},
                    measures=(("v", "sum", "commission", MONEY, "Commission (USD)", "العمولة (دولار)"),
                              ("p", "sum", "paid_amount", MONEY, "Paid out (USD)", "المصروف (دولار)"),
                              ("r", "sum", "remaining", MONEY, "Not paid yet (USD)", "لم يُصرف بعد (دولار)"),
                              ("n", "count", None, COUNT, "Commissions", "العمولات"))),
            Section("withdrawals", "Payouts", "المدفوعات", pin=lambda b: {"user_id": b.user_id})),
           subject="broker", kind="statement"),
    # ------------------------------------------------------------ digital ownership (4)
    Report("R-40", "ownership", "Smart contracts register", "سجل العقود الذكية",
           "Every property contract on the blockchain: property, network, address, standard, version, deployment, "
           "units (register and on-chain), state and audit report — and the properties with no contract yet.",
           "كل عقد ذكي للعقارات على البلوكشين: العقار والشبكة والعنوان والمعيار والإصدار والنشر والوحدات (السجل "
           "والبلوكشين) والحالة وتقرير التدقيق — والعقارات التي لا عقد لها بعد.",
           (Section("contracts", columns=C("property", "address", "network", "standard", "version", "deployed", "tx",
                                           "supply", "held", "onchain_supply", "supply_diff", "state", "audit_ref",
                                           "explorer"),
                    use_period=False),
            Section("properties", "Properties without a smart contract", "عقارات بلا عقد ذكي",
                    columns=C("ref", "name", "country", "published", "supply"),
                    params={"filters": {"no_contract": True}}, use_period=False))),
    Report("R-41", "ownership", "Blockchain transactions", "معاملات البلوكشين",
           "Every on-chain transaction of client wallets.", "كل معاملات محافظ العملاء على البلوكشين.",
           (Section("chain_txs", columns=C("date", "hash", "type", "direction", "wallet", "party", "counterparty",
                                           "property", "units", "amount", "linked", "contract", "status", "block")),)),
    Report("R-42", "ownership", "Holdings reconciliation", "مطابقة الملكية",
           "Differences between the ownership record and the blockchain — per contract and per wallet — the "
           "settlements and purchases still pending or failed, and the runs that checked them.",
           "الفروقات بين سجل الملكية والبلوكشين — لكل عقد ولكل محفظة — والتسويات وعمليات الشراء المعلقة أو "
           "الفاشلة، وعمليات المطابقة التي فحصتها.",
           (Section("exceptions", "Ownership differences (open)", "فروقات الملكية (المفتوحة)",
                    params={"filters": {"kind": ["ownership_diff"], "open_only": True}}, use_period=False),
            Section("contracts", "Per contract: issued on-chain against held in the record",
                    "لكل عقد: الصادر على البلوكشين مقابل المملوك في السجل", use_period=False,
                    columns=C("property", "address", "network", "held", "onchain_supply", "supply_diff", "checked",
                              "state")),
            Section("chain_reads", "Per wallet: record against blockchain (last check)",
                    "لكل محفظة: السجل مقابل البلوكشين (آخر فحص)", use_period=False,
                    columns=C("party", "wallet", "property", "record", "onchain", "difference", "matches", "read_at")),
            Section("exceptions", "Settlements pending or failed (open)", "التسويات المعلقة أو الفاشلة (المفتوحة)",
                    params={"filters": {"kind": ["settlement_failed"], "open_only": True}}, use_period=False),
            Section("purchases", "Paid after the contract was deployed, not issued on-chain",
                    "مدفوعة بعد نشر العقد ولم تصدر على البلوكشين", use_period=False,
                    params={"filters": {"status": ["completed"], "issued_here": True, "on_chain": False,
                                        "has_contract": True}},
                    columns=C("ref", "date", "investor", "property", "channel", "units", "value", "minted")),
            Section("purchases", "Purchases pending or failed (refunds apart)",
                    "عمليات الشراء المعلقة أو الفاشلة (دون المستردة)",
                    params={"filters": {"status": ["pending", "processing", "failed"], "refunded": False}},
                    columns=C("ref", "date", "investor", "property", "channel", "units", "value", "status")),
            Section("recon_runs", "On-chain reconciliation runs", "عمليات مطابقة البلوكشين",
                    params={"filters": {"kind": ["onchain"]}}))),
    Report("R-43", "ownership", "Certificates issued & pending", "الشهادات الصادرة والمعلقة",
           "Certificates issued in the period, and completed purchases still waiting for one.",
           "الشهادات الصادرة خلال الفترة، وعمليات الشراء المكتملة التي تنتظر شهادة.",
           (Section("certificates", "Issued", "الصادرة"),
            Section("pending_certificates", "Pending", "المعلقة", use_period=False))),
    # ------------------------------------------------------------ compliance & audit (4)
    Report("R-44", "compliance", "Missing & expired documents", "المستندات الناقصة والمنتهية",
           "Current documents expired or expiring within the warning period (archiving settings), documents whose "
           "copy could not be retrieved, and approved investors, companies, providers and brokers with no document "
           "archived.",
           "المستندات الحالية المنتهية أو التي تنتهي خلال فترة التنبيه (إعدادات الأرشفة)، والمستندات التي تعذّر "
           "استرجاع نسختها، والمستثمرون والشركات والمزودون والوسطاء المعتمدون بلا مستندات مؤرشفة.",
           (Section("documents", "Expired or expiring", "منتهية أو قاربت",
                    params={"filters": {"expiring": True, "current": True}},
                    use_period=False),
            Section("documents", "Retrieval failed", "تعذّر الاسترجاع",
                    params={"filters": {"archive": ["failed"]}}, use_period=False),
            Section("investors", "Verified, no document archived", "متحقق منهم بلا مستند مؤرشف",
                    columns=C("ref", "name", "email", "kyc", "kyc_approved"),
                    params={"filters": {"kyc": ["approved"], "no_documents": True}}, use_period=False),
            *[Section(ds, f"{en}: approved, no document archived", f"{ar}: معتمدون بلا مستند مؤرشف",
                      params={"filters": {"status": ["approved"], "no_documents": True}}, use_period=False)
              for ds, en, ar in (("developers", "Developers", "المطورون"), ("owners", "Owners", "الملاك"),
                                 ("lps", "Liquidity providers", "مزودو السيولة"), ("partners", "Partners", "الشركاء"),
                                 ("brokers", "Brokers", "الوسطاء"))])),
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
           # M01-D: the summary screen is approved as this report — it holds every figure the screen holds
           kpi_codes=("K-01", "K-04", "K-05", "K-07", "K-08", "K-11", "K-12", "K-13", "K-14", "K-15", "K-19", "K-22",
                      "K-25", "K-27", "K-28", "K-30", "K-31", "K-33", "K-35"), kind="kpis"),
    Report("R-49", "management", "Growth KPIs", "مؤشرات النمو",
           "Growth and sales KPIs with their definitions.", "مؤشرات النمو والمبيعات مع تعريفاتها.",
           kpi_codes=("K-01", "K-02", "K-03", "K-04", "K-05", "K-06", "K-07", "K-08", "K-09", "K-10", "K-11", "K-12"),
           kind="kpis"),
    Report("R-50", "management", "Funding & acquisition pack", "حزمة التمويل والاستحواذ",
           "The funding / due-diligence pack (internal and redacted external versions).",
           "حزمة التمويل والفحص النافي للجهالة (نسخة داخلية ونسخة خارجية محجوبة).", kind="pack"),
    # ------------------------------------------------------------ M05-D: developers & owners (2)
    *(Report(code, "properties", "Sales & settlements statement — " + who_en, "كشف المبيعات والتسويات — " + who_ar,
             "One " + who_en.lower() + ": its properties, the sales from their offering, the proceeds credited to "
             "its wallet and the withdrawals that settled them.",
             "لكل " + who_ar + ": عقاراته، والمبيعات من طرحها، والحصيلة المضافة إلى محفظته، والسحوبات التي سوّتها.",
             (Section("properties", "Its properties", "عقاراته", pin=prop_pin, use_period=False, live_only=True,
                      columns=C("ref", "name", "project", "offering", "supply", "sold", "test_units", "remaining",
                                "sales", "buyers"),
                      pdf=("name", "project", "offering", "supply", "sold", "test_units", "remaining", "sales",
                           "buyers")),
              Section("purchases", "Sales of its properties", "مبيعات عقاراته",
                      pin=lambda o, k=kind: {f"sold_of_{k}": str(o.pk)}, live_only=True,
                      pdf=("ref", "date", "investor", "property", "channel", "units", "unit_price", "value", "paid")),
              Section("platform_ledger", "Proceeds credited to its wallet", "الحصيلة المضافة إلى محفظته",
                      pin=lambda o, k=kind: {f"credited_to_{k}": str(o.pk)},
                      columns=C("date", "category", "amount", "currency", "property", "source", "memo")),
              Section("withdrawals", "Settlements — its withdrawals", "التسويات — سحوباته",
                      pin=lambda o: {"user_id": o.user_id},
                      pdf=("ref", "date", "amount", "currency", "method", "destination", "status", "processed",
                           "payout_ref"))),
             subject=kind, kind="statement")
      for code, kind, who_en, who_ar, prop_pin in (
          ("R-51", "developer", "Developer", "مطور", lambda o: {"developer_account_id": o.pk}),
          ("R-52", "owner", "Owner", "مالك", lambda o: {"owner_links__owner_id": o.pk}))),
    # ------------------------------------------------------------ M08-D: the liquidity market report
    Report("R-53", "markets", "Liquidity market report", "تقرير سوق السيولة",
           "Every exit request to liquidity providers in the period — received, pending, executed and closed — with "
           "units, value, fees and the providers' share, by status and by provider.",
           "كل طلبات التخارج لمزودي السيولة خلال الفترة — الواردة والمعلقة والمنفذة والمغلقة — بالوحدات والقيمة "
           "والرسوم وحصة المزودين، حسب الحالة وحسب المزود.",
           (Section("lp_deals", "By status", "حسب الحالة", group_by=("status",),
                    measures=(("n", "count", None, COUNT, "Requests", "الطلبات"),
                              ("u", "sum", "units", COUNT, "Units", "الوحدات"),
                              ("v", "sum", "value", MONEY, "Value (USD)", "القيمة (دولار)"),
                              ("f", "sum", "fee", MONEY, "Seller fees (USD)", "رسوم البائعين (دولار)"),
                              ("s", "sum", "lp_share", MONEY, "Providers' share (USD)", "حصة المزودين (دولار)"))),
            Section("lp_deals", "Executed, by provider", "المنفذة حسب المزود", group_by=("lp",),
                    params={"filters": {"status": ["completed"]}}, period_filter="completed",
                    measures=(("n", "count", None, COUNT, "Requests", "الطلبات"),
                              ("u", "sum", "units", COUNT, "Units", "الوحدات"),
                              ("v", "sum", "value", MONEY, "Value (USD)", "القيمة (دولار)"),
                              ("s", "sum", "lp_share", MONEY, "Fee share (USD)", "حصة الرسوم (دولار)"),
                              ("h", "avg", "time_to_deal", "hours", "Hours to execution", "ساعات التنفيذ"))),
            Section("lp_deals", "Pending — waiting for a provider", "المعلقة — بانتظار مزود",
                    params={"filters": {"open": True}}, use_period=False,
                    columns=C("ref", "listed", "seller", "property", "units", "unit_price", "value", "expires")),
            Section("lp_deals", "All requests", "كل الطلبات",
                    columns=C("ref", "listed", "seller", "lp", "property", "units", "unit_price", "value", "cash", "fee",
                              "lp_share", "status", "completed", "time_to_deal", "tx")))),
    # M10-D: any wallet's statement — its money, kept apart from the units it holds
    Report("R-54", "finance", "Wallet statement", "كشف حساب المحفظة",
           "One wallet in the period: opening and closing balance, money in and out, what is available and reserved "
           "now, and every entry with the operation that created it, its status, property and counterparty. The "
           "units it holds are listed apart, with what the last check read on the blockchain.",
           "محفظة واحدة خلال الفترة: الرصيد الافتتاحي والختامي، والوارد والصادر، والمتاح والمحجوز حالياً، وكل قيد مع "
           "العملية التي أنشأته وحالتها وعقارها والطرف المقابل. والوحدات التي يملكها صاحبها مدرجة على حدة، مع ما قرأه "
           "آخر فحص على البلوكشين.",
           (Section("wallet_entries", "Wallet movements", "حركة المحفظة", pin=lambda w: {"balance_id": w.pk},
                    params={"sort": "date"},
                    columns=C("ref", "date", "source", "type", "amount", "balance_after", "status", "linked",
                              "record_status", "property", "counterparty", "memo"),
                    pdf=("date", "source", "type", "amount", "balance_after", "linked", "record_status", "property",
                         "counterparty")),
            Section("holdings", "Units held now (digital ownership — not money)",
                    "الوحدات المملوكة حالياً (ملكية رقمية — ليست أموالاً)",
                    pin=lambda w: {"wallet__user_id": w.user_id}, use_period=False,
                    pdf=("property", "units", "locked", "value", "pct", "acquired", "status")),
            Section("chain_reads", "The same units on the blockchain (last check; properties with a contract)",
                    "الوحدات نفسها على البلوكشين (آخر فحص؛ العقارات التي لها عقد ذكي)", pin=lambda w: {"wallet__user_id": w.user_id},
                    use_period=False, no_totals=True,
                    columns=C("property", "record", "onchain", "difference", "matches", "read_at"))),
           subject="wallet", kind="statement"),
    # ------------------------------------------------------------ after-sales & requests (M12-D)
    Report("R-55", "aftersales", "Exceptions by status", "الاستثناءات حسب الحالة",
           "Every exception still open with its owner and age, and those detected in the period with what was done "
           "and its result.",
           "كل استثناء ما زال مفتوحاً مع مسؤوله وعمره، وما رُصد خلال الفترة مع الإجراء المتخذ ونتيجته.",
           (Section("exceptions", "Open now", "المفتوحة الآن", params={"filters": {"open_only": True}},
                    use_period=False,
                    pdf=("ref", "detected", "kind", "subject", "party", "amount", "status", "assignee", "age_days")),
            Section("exceptions", "Detected in the period", "المرصودة خلال الفترة",
                    columns=C("ref", "detected", "kind", "subject", "party", "property", "amount", "status",
                              "assignee", "action", "resolution", "resolved", "resolved_by", "age_days"),
                    pdf=("ref", "detected", "kind", "subject", "party", "status", "assignee", "action",
                         "resolution")))),
    Report("R-56", "aftersales", "Requests & support", "الطلبات والدعم",
           "Requests still open with their owner and how long they have waited, and every request opened in the "
           "period: requester, status, owner, first response, close date, handling time and linked transaction.",
           "الطلبات المفتوحة مع مسؤولها ومدة انتظارها، وكل طلب فُتح خلال الفترة: مقدم الطلب والحالة والمسؤول وأول رد "
           "وتاريخ الإغلاق وزمن المعالجة والمعاملة المرتبطة.",
           (Section("tickets", "Open now", "المفتوحة الآن", params={"filters": {"open": True}}, use_period=False,
                    pdf=("reference", "date", "requester", "subject", "priority", "status", "assignee",
                         "handling_hours", "linked")),
            Section("tickets", "Opened in the period", "المفتوحة خلال الفترة",
                    columns=C("reference", "date", "requester", "subject", "category", "priority", "status",
                              "assignee", "first_response", "first_response_hours", "closed", "handling_hours",
                              "linked"),
                    pdf=("reference", "date", "requester", "category", "status", "assignee", "closed",
                         "handling_hours", "linked")))),
    Report("R-57", "aftersales", "Transfers & gifts", "التحويلات والهدايا",
           "Gifts, family and inheritance transfers created in the period — units and wallet amounts apart — with "
           "their status, and those still waiting to go out.",
           "الهدايا وتحويلات العائلة والميراث المنشأة خلال الفترة — الوحدات ومبالغ المحافظ كلٌّ على حدة — مع حالتها، "
           "وما زال ينتظر التسليم.",
           (Section("transfers", "Units transferred", "تحويلات الوحدات", params={"filters": {"asset": ["units"]}},
                    pdf=("ref", "date", "kind", "sender", "recipient", "property", "units", "deliver_on", "status")),
            Section("transfers", "Wallet amounts transferred", "تحويلات مبالغ المحافظ",
                    params={"filters": {"asset": ["cash"]}},
                    pdf=("ref", "date", "kind", "sender", "recipient", "amount", "fee", "deliver_on", "status")),
            Section("transfers", "Waiting to go out", "بانتظار التسليم",
                    params={"filters": {"status": ["scheduled", "waiting"]}}, use_period=False,
                    pdf=("ref", "date", "kind", "asset", "sender", "recipient", "property", "deliver_on", "status")))),
    Report("R-58", "aftersales", "Distributions & payouts", "التوزيعات والمدفوعات للمستثمرين",
           "Distributions paid in the period per property, and each investor's payout with whether it reached the "
           "wallet.",
           "التوزيعات المصروفة خلال الفترة لكل عقار، وحصة كل مستثمر مع ما إذا أضيفت إلى محفظته.",
           (Section("distributions", "Distributions", "التوزيعات", params={"filters": {"status": ["paid"]}},
                    pdf=("ref", "property", "period", "type", "pool", "holders", "pay_date", "status")),
            Section("distribution_payouts", "Payouts to investors", "المدفوعات للمستثمرين",
                    pdf=("ref", "investor", "distribution", "property", "period", "units", "amount", "credited",
                         "date")))),
    Report("R-59", "aftersales", "Family, beneficiaries & inheritance", "العائلة والمستفيدون والميراث",
           "Inheritance claims submitted in the period with their decision and the transfers they produced, "
           "beneficiaries named, and family accounts.",
           "مطالبات الميراث المقدمة خلال الفترة مع قرارها والتحويلات الناتجة عنها، والمستفيدون المسمَّون، "
           "والحسابات العائلية.",
           (Section("estate_claims", "Inheritance claims", "مطالبات الميراث",
                    pdf=("ref", "holder", "claimant", "date_of_death", "status", "decided", "decided_by",
                         "transfers", "date")),
            Section("beneficiaries", "Beneficiaries", "المستفيدون", use_period=False,
                    pdf=("holder", "name", "relationship", "percent", "date", "claimed")),
            Section("family_accounts", "Family accounts", "الحسابات العائلية", use_period=False,
                    pdf=("investor", "member", "relationship", "status", "access", "allocation", "transferred",
                         "transfers")))),
    Report("R-60", "aftersales", "Installments collected", "الأقساط المحصّلة",
           "Installments paid in the period, with who paid them, the plan and property, and the amount and fee.",
           "الأقساط المسددة خلال الفترة، مع من سددها والخطة والعقار والمبلغ والرسوم.",
           (Section("installments", "Paid in the period", "المسددة خلال الفترة",
                    params={"filters": {"status": ["paid"]}, "sort": "paid_at"}, period_filter="paid_on",
                    columns=C("ref", "paid_at", "paid_by", "investor", "property", "plan", "sequence", "due",
                              "amount", "fee"),
                    pdf=("ref", "paid_at", "paid_by", "property", "plan", "sequence", "due", "amount", "fee")),)),
    # ------------------------------------------------------------ the registers (provider fees, assets, expenses, rights)
    Report("R-61", "registers", "Provider costs against fee revenue", "تكاليف المزودين مقابل إيرادات الرسوم",
           "Provider fees of the period by provider, by service and by platform (refunds and reversals subtract; a "
           "fee booked as an expense is counted once, in the expenses), next to the platform's fee revenue of the "
           "same period by source, then every fee with its operation and payment state.",
           "رسوم المزودين خلال الفترة حسب المزود والخدمة والمنصة (الاستردادات والعكوس تُطرح؛ والرسم المسجل كمصروف "
           "يُحتسب مرة واحدة ضمن المصروفات)، بجانب إيرادات رسوم المنصة للفترة نفسها حسب المصدر، ثم كل رسم مع عمليته "
           "وحالة سداده.",
           (Section("provider_fees", "By provider", "حسب المزود", group_by=("provider",),
                    params={"filters": {"counted": True}},
                    measures=(("v", "sum", "total_usd", MONEY, "Fees (USD)", "الرسوم (دولار)"),
                              ("n", "count", None, COUNT, "Records", "السجلات"))),
            Section("provider_fees", "By service", "حسب الخدمة", group_by=("provider", "service"),
                    params={"filters": {"counted": True}},
                    measures=(("v", "sum", "total_usd", MONEY, "Fees (USD)", "الرسوم (دولار)"),
                              ("n", "count", None, COUNT, "Records", "السجلات"))),
            Section("provider_fees", "By platform", "حسب المنصة", group_by=("platform",),
                    params={"filters": {"counted": True}},
                    measures=(("v", "sum", "total_usd", MONEY, "Fees (USD)", "الرسوم (دولار)"),)),
            Section("platform_ledger", "Fee revenue of the same period", "إيرادات الرسوم للفترة نفسها",
                    group_by=("category",), params={"filters": {"book": ["revenue"]}},
                    measures=(("v", "sum", "amount", MONEY, "Revenue (USD)", "الإيرادات (دولار)"),)),
            Section("provider_fees", "Every fee", "كل الرسوم",
                    columns=C("ref", "date", "provider", "service", "kind", "description", "total", "currency",
                              "total_usd", "platform", "transaction", "payment_status", "paid_date", "expense",
                              "origin"),
                    pdf=("date", "provider", "service", "kind", "total", "currency", "total_usd", "payment_status",
                         "expense")))),
    Report("R-62", "registers", "Expenses due, paid and remaining", "المصروفات المستحقة والمدفوعة والمتبقية",
           "Approved expenses of the period by category, by platform and legal entity (shared expenses by their "
           "split) and by provider, with what was paid and what remains, in USD; the payments made in the period; "
           "and every expense still to be paid now with its due date.",
           "المصروفات المعتمدة خلال الفترة حسب التصنيف والمنصة والكيان القانوني (المشتركة حسب توزيعها) والمزود، مع "
           "المدفوع والمتبقي بالدولار؛ والدفعات المسددة خلال الفترة؛ وكل مصروف ما زال مستحق السداد الآن مع تاريخ "
           "استحقاقه.",
           (Section("expenses", "By category", "حسب التصنيف", group_by=("category",),
                    params={"filters": {"counted": True}},
                    measures=(("v", "sum", "total_usd", MONEY, "Total (USD)", "الإجمالي (دولار)"),
                              ("p", "sum", "paid_usd", MONEY, "Paid (USD)", "المدفوع (دولار)"),
                              ("r", "sum", "remaining_usd", MONEY, "Remaining (USD)", "المتبقي (دولار)"))),
            Section("expense_shares", "By platform and legal entity", "حسب المنصة والكيان القانوني",
                    group_by=("platform", "entity"), params={"filters": {"counted": True}},
                    measures=(("v", "sum", "amount_usd", MONEY, "Total (USD)", "الإجمالي (دولار)"),
                              ("p", "sum", "paid_usd", MONEY, "Paid (USD)", "المدفوع (دولار)"))),
            Section("expenses", "By beneficiary", "حسب الجهة المستفيدة", group_by=("payee",),
                    params={"filters": {"counted": True}},
                    measures=(("v", "sum", "total_usd", MONEY, "Total (USD)", "الإجمالي (دولار)"),
                              ("r", "sum", "remaining_usd", MONEY, "Remaining (USD)", "المتبقي (دولار)"))),
            Section("expense_payments", "Payments made in the period", "الدفعات المسددة خلال الفترة",
                    columns=C("date", "expense", "description", "amount", "currency", "amount_usd", "method",
                              "account", "reference")),
            Section("expenses", "Still to be paid now", "ما زال مستحق السداد الآن",
                    params={"filters": {"outstanding": True}, "sort": "due_date"}, use_period=False,
                    columns=C("ref", "date", "description", "category", "payee", "platform", "entity", "total",
                              "paid", "remaining", "currency", "due_date", "status"),
                    pdf=("ref", "description", "payee", "total", "paid", "remaining", "currency", "due_date",
                         "status")))),
    Report("R-63", "registers", "Technical commitments and renewals", "الالتزامات التقنية والتجديدات",
           "The monthly cost of the technical subscriptions in force by category, the renewals overdue and due in "
           "the next 30 days with who follows them up, the backups never restore-tested, and the renewals, "
           "cancellations and restore tests recorded in the period.",
           "التكلفة الشهرية للاشتراكات التقنية السارية حسب التصنيف، والتجديدات المتأخرة والمستحقة خلال 30 يوماً مع "
           "مسؤول متابعتها، والنسخ الاحتياطية التي لم تُختبر استعادتها، والتجديدات والإلغاءات واختبارات الاستعادة "
           "المسجلة خلال الفترة.",
           (Section("tech_assets", "Monthly commitments by category", "الالتزامات الشهرية حسب التصنيف",
                    group_by=("category",), use_period=False,
                    measures=(("v", "sum", "monthly_usd", MONEY, "Per month (USD)", "شهرياً (دولار)"),
                              ("n", "count", None, COUNT, "Assets", "الأصول"))),
            Section("tech_assets", "Overdue", "المتأخرة", params={"filters": {"overdue": True}}, use_period=False,
                    columns=C("ref", "name", "category", "provider", "criticality", "next", "cycle", "cost",
                              "currency", "auto_renew", "follow_up"),
                    pdf=C("ref", "name", "category", "provider", "criticality", "next", "cost", "currency", "follow_up")),
            Section("tech_assets", "Due in the next 30 days", "المستحقة خلال 30 يوماً",
                    params={"filters": {"due_soon": True}}, use_period=False,
                    columns=C("ref", "name", "category", "provider", "criticality", "next", "cycle", "cost",
                              "currency", "auto_renew", "cancel", "follow_up"),
                    pdf=C("ref", "name", "provider", "next", "cost", "currency", "auto_renew", "cancel", "follow_up")),
            Section("tech_assets", "Backups never restore-tested", "نسخ احتياطية لم تُختبر استعادتها",
                    params={"filters": {"no_restore_test": True}}, use_period=False,
                    columns=C("ref", "name", "backup_location", "backup_frequency", "follow_up")),
            Section("asset_events", "Recorded in the period", "المسجل خلال الفترة",
                    columns=C("date", "asset", "kind", "note", "new_renewal", "amount", "restore", "responsible")))),
    Report("R-64", "registers", "Ownership and rights statement", "بيان الملكية والحقوق",
           "Every platform, asset, account and code base the company holds a right over: the right, its holder, "
           "its document, scope and term, and whether its file is complete — then the files with a document "
           "missing, expired or pending review, and the rights ending in the next 30 days.",
           "كل منصة وأصل وحساب وكود للشركة حق عليه: نوع الحق وصاحبه ومستنده ونطاقه ومدته ومدى اكتمال ملفه — ثم "
           "الملفات التي ينقصها مستند أو انتهى أو ينتظر المراجعة، والحقوق التي تنتهي خلال 30 يوماً.",
           (Section("rights", "By what it covers", "حسب ما يغطيه", group_by=("subject", "right_type"), use_period=False,
                    measures=(("n", "count", None, COUNT, "Records", "السجلات"),)),
            Section("rights", "The register", "السجل", use_period=False,
                    columns=C("ref", "title", "subject", "right_type", "asset", "platforms", "legal_holder",
                              "counterparty", "document_no", "status", "expires_on", "completeness", "documents"),
                    pdf=("title", "subject", "right_type", "legal_holder", "status", "expires_on", "completeness")),
            Section("rights", "Incomplete files", "الملفات غير المكتملة", params={"filters": {"incomplete": True}},
                    use_period=False, columns=C("ref", "title", "legal_holder", "status", "missing",
                                                "completion_owner")),
            Section("rights", "Ending in the next 30 days", "تنتهي خلال 30 يوماً",
                    params={"filters": {"expiring": True}}, use_period=False,
                    columns=C("ref", "title", "legal_holder", "expires_on", "renewal_on", "status")))),
    Report("R-65", "registers", "Register documents and alerts", "مستندات السجلات وتنبيهاتها",
           "The alerts still open (renewals, expiries, incomplete files, expenses due) with who follows them up, and "
           "the documents uploaded in the period with their review status.",
           "التنبيهات المفتوحة (التجديدات والانتهاءات والملفات غير المكتملة والمصروفات المستحقة) مع مسؤول متابعتها، "
           "والمستندات المرفوعة خلال الفترة مع حالة مراجعتها.",
           (Section("register_alerts", "Open alerts", "التنبيهات المفتوحة", params={"filters": {"status": ["open"]}},
                    use_period=False),
            Section("register_documents", "Uploaded in the period", "المرفوعة خلال الفترة",
                    columns=C("uploaded_at", "record_type", "record", "doc_type", "title", "version", "status",
                              "expires_on", "uploaded_by")))),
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
        if section.period_filter:
            params.setdefault("filters", {})[section.period_filter] = dict(period)
        else:
            params["period"] = dict(period)
    if section.pin and subject is not None:
        params["pin"] = {k: str(v) for k, v in section.pin(subject).items()}
        if not section.live_only:
            params["include_test"] = True   # a statement shows the subject's own records
    if extra:
        fixed = set((raw.get("filters") or {}).keys()) if isinstance(raw, dict) else set()
        for k, v in extra.items():
            if k == "filters":
                # a person's filter narrows the section; it never replaces what defines the report
                params.setdefault("filters", {}).update({fk: fv for fk, fv in v.items() if fk not in fixed})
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
    if head["params"].get("q") and grant is not None and grant.column_mode("personal") != "raw":
        # a saved search is applied, never sent back to a role that does not see people
        head["params"].pop("q")
        head["q_masked"] = True
    if section.group_by:
        res = ds_base.group(ds, params, grant)
        # an average time reads to one decimal ("2.5" hours), as on screen — not the engine's four
        timed = [m[0] for m in section.measures if m[3] in ("hours", "days")]
        for row in [*res["groups"], res["totals"]] if timed else ():
            for k in timed:
                if row.get(k) not in (None, ""):
                    row[k] = str(round(float(row[k]), 1))
        head.update({"by": res["by"], "groups": res["groups"], "totals": {} if section.no_totals else res["totals"],
                     "series": [{"key": m[0], "fn": m[1], "column": m[2], "unit": m[3], "en": m[4], "ar": m[5]}
                                for m in section.measures],
                     "labels": {**res.get("labels", {}),
                                **{b: {k: list(v) for k, v in (ds.col(b).choices or {}).items()}
                                   for b in res["by"] if ds.col(b) is not None and ds.col(b).choices}}})
    else:
        res = ds_base.query(ds, dict(params, page=page, page_size=page_size), grant)
        head.update(res)
    return head


def report_allowed(r: Report | None, grant, sections=None) -> bool:
    """Whether the role may open every list the report reads (M15-C1: the audit trail and access log)."""
    secs = sections if sections is not None else (r.sections if r is not None else ())
    return all(ds_base.allowed(ds_base.get(s.dataset), grant) for s in secs)


def assert_report_allowed(r: Report | None, grant, sections=None):
    if not report_allowed(r, grant, sections):
        raise ReportError("Your role cannot open this report.")


def describe_report(r: Report, grant=None):
    return {"code": r.code, "category": r.category, "category_en": CATEGORIES[r.category][0],
            "category_ar": CATEGORIES[r.category][1], "en": r.en, "ar": r.ar, "description_en": r.desc_en,
            "description_ar": r.desc_ar, "kind": r.kind, "subject": r.subject,
            "subject_en": SUBJECTS[r.subject][1] if r.subject else None,
            "subject_ar": SUBJECTS[r.subject][2] if r.subject else None,
            "subject_dataset": SUBJECTS[r.subject][0] if r.subject else None,
            "sections": [{"dataset": s.dataset, "en": s.en or ds_base.get(s.dataset).en,
                          "ar": s.ar or ds_base.get(s.dataset).ar, "grouped": bool(s.group_by),
                          "scope": ds_base.scope_supported(ds_base.get(s.dataset)),
                          "filters": [f.key for f in ds_base.get(s.dataset).filters
                                      if ds_base.filter_usable(f, grant) and f.key not in ((s.params.get("filters") or {}) if isinstance(s.params, dict)
                                                       else {})]}
                         for s in r.sections],
            "kpis": list(r.kpi_codes),
            "uses_period": any(s.use_period and ds_base.get(s.dataset).date_field for s in r.sections) or bool(r.kpi_codes)}


def subject_label(report: Report, subject, grant, lang: str = "en") -> str:
    """The statement's subject as a person reads it — and masked exactly like that role sees the
    person in the lists (a property's name is not personal data)."""
    from .permissions import mask_text

    if subject is None:
        return ""
    if report.subject == "property":
        return (getattr(subject, "name_ar", "") if lang == "ar" else "") or subject.name
    if report.subject in ("investor", "wallet"):
        person = subject.user if report.subject == "wallet" else subject
        prof = getattr(person, "profile", None)
        raw = (getattr(prof, "full_name", "") or "") or person.email
        if report.subject == "wallet":   # the owner masked as the role sees them; the currency never is
            name = raw if grant is None or grant.column_mode("personal") == "raw" else mask_text(raw)
            return f"{name} · {subject.currency}"
    else:   # lp / broker
        raw = (getattr(subject, "company_name", "") or getattr(subject, "contact_name", "")
               or getattr(subject, "email", "") or "")
    if grant is None or grant.column_mode("personal") == "raw":
        return raw
    return mask_text(raw)


# --------------------------------------------------------------------------- #
# Report options (E1): a scope over every section (property · property country · party ·
# investor residence) and each section's own dataset filters (status, channel…).
# --------------------------------------------------------------------------- #
def clean_options(sections, options) -> dict:
    options = options if isinstance(options, dict) else {}
    scope = {k: str(v) for k, v in (options.get("scope") or {}).items()
             if k in ds_base.SCOPE_KEYS and v not in (None, "", [])}
    per = {}
    for k, v in (options.get("section_filters") or {}).items():
        try:
            i = int(k)
        except (TypeError, ValueError):
            continue
        if not (0 <= i < len(sections)) or not isinstance(v, dict):
            continue
        keys = {f.key for f in ds_base.get(sections[i].dataset).filters}
        f = {fk: fv for fk, fv in v.items() if fk in keys and fv not in (None, "", [], {})}
        if f:
            per[str(i)] = f
    # E16: each list section pages and sorts on its own ("2": 3 → section 2 on page 3; "-date" newest first)
    pages, sorts = {}, {}
    for k, v in (options.get("section_pages") or {}).items():
        try:
            i, n = int(k), int(v)
        except (TypeError, ValueError):
            continue
        if 0 <= i < len(sections) and n >= 1:
            pages[str(i)] = n
    for k, v in (options.get("section_sort") or {}).items():
        try:
            i = int(k)
        except (TypeError, ValueError):
            continue
        if not (0 <= i < len(sections)) or sections[i].group_by or not isinstance(v, str):
            continue
        col = ds_base.get(sections[i].dataset).col(v.lstrip("-"))
        if col is not None and col.sortable:
            sorts[str(i)] = v
    out = {"scope": scope, "section_filters": per}
    # M02-D: a statement of just some of its parts (investments only, wallet only…) — by section number
    only = set()
    for v in (options.get("only") or []) if isinstance(options.get("only"), (list, tuple)) else []:
        try:
            i = int(v)
        except (TypeError, ValueError):
            continue
        if 0 <= i < len(sections):
            only.add(i)
    if only and len(only) < len(sections):
        out["only"] = sorted(only)
    if pages:
        out["section_pages"] = pages
    if sorts:
        out["section_sort"] = sorts
    return out


def section_extra(options, i):
    extra = {}
    if (options or {}).get("scope"):
        extra["scope"] = options["scope"]
    f = ((options or {}).get("section_filters") or {}).get(str(i))
    if f:
        extra["filters"] = f
    srt = ((options or {}).get("section_sort") or {}).get(str(i))
    if srt:
        extra["sort"] = srt
    return extra or None


def section_included(options, i) -> bool:
    only = (options or {}).get("only")
    return not only or i in only


def options_text(sections, options, lang, grant=None) -> str:
    """What a file was filtered by, in words (E4) — '' when nothing beyond the period."""
    ar = lang == "ar"
    names = {"property": ("Property", "العقار"), "country": ("Property country", "دولة العقار"),
             "party": ("Account", "الحساب"), "residence": ("Investor residence", "دولة إقامة المستثمر")}
    parts = []
    scope = (options or {}).get("scope") or {}
    for k, v in scope.items():
        shown = v
        if k == "property":
            from apps.properties.models import Property

            try:
                p = Property.objects.filter(Q(pk=v) | Q(slug=v)).first()
            except Exception:  # noqa: BLE001 — a slug that is not a pk
                p = Property.objects.filter(slug=v).first()
            shown = (p.name_ar or p.name) if (p and ar) else (p.name if p else v)
        elif k == "party":
            shown = "•••"   # never a person's identity in the file header
        parts.append(f"{names[k][1 if ar else 0]}: {shown}")
        unsupported = [(s.ar or ds_base.get(s.dataset).ar) if ar else (s.en or ds_base.get(s.dataset).en)
                       for i, s in enumerate(sections)
                       if section_included(options, i) and not ds_base.scope_supported(ds_base.get(s.dataset))[k]]
        if unsupported:
            parts.append(("غير مطبق على: " + "، ".join(unsupported)) if ar
                         else ("not applicable to: " + ", ".join(unsupported)))
    for i, f in ((options or {}).get("section_filters") or {}).items():
        s = sections[int(i)]
        ds = ds_base.get(s.dataset)
        title = (s.ar or ds.ar) if ar else (s.en or ds.en)
        bits = []
        for fk, fv in f.items():
            flt = next((x for x in ds.filters if x.key == fk), None)
            if flt is not None and not ds_base.filter_usable(flt, grant):
                continue   # never applied for this role, so never named
            label = (flt.ar if ar else flt.en) if flt else fk
            if flt is not None:
                from .exports import _filter_text

                val = _filter_text(flt, list(fv) if isinstance(fv, tuple) else fv, ar)
            else:
                val = ", ".join(map(str, fv)) if isinstance(fv, (list, tuple)) else str(fv)
            bits.append(f"{label} = {val}")
        if bits:
            parts.append(f"{title}: " + "; ".join(bits))
    if (options or {}).get("only"):
        names = [(sections[i].ar or ds_base.get(sections[i].dataset).ar) if ar
                 else (sections[i].en or ds_base.get(sections[i].dataset).en) for i in options["only"]]
        parts.insert(0, ("الأقسام: " + "، ".join(names)) if ar else ("Sections: " + ", ".join(names)))
    return " · ".join(parts)


def run(report: Report, grant, period=None, subject_id=None, page=1, page_size=50, options=None):
    assert_report_allowed(report, grant)
    period = kpis.resolve_period(period) if period else None
    subject = subject_object(report, subject_id)
    options = clean_options(report.sections, options)
    out = {"report": describe_report(report, grant), "period": period, "options": options,
           "subject": {"id": str(subject.pk), "label": subject_label(report, subject, grant, ds_base.LANG.get())}
           if subject is not None else None}
    if report.kind == "kpis":
        p = period or kpis.resolve_period(None)
        out["period"] = p
        out["kpis"] = [kpis.compute(kpis.BY_CODE[c], grant, p, "previous") for c in report.kpi_codes]
        return out
    bal = statement_balances(report, subject, period)
    if bal is not None:
        bal["whole_account"] = bool(options["scope"])   # balances are the account's, never narrowed by a scope
        out["balances"] = bal
    out["sections"] = []
    for i, s in enumerate(report.sections):
        if not section_included(options, i):
            continue
        sp = (options.get("section_pages") or {}).get(str(i), page)
        head = run_section(s, grant, period, subject, sp, page_size, section_extra(options, i))
        sup = ds_base.scope_supported(ds_base.get(s.dataset))
        head["scope_not_applied"] = [k for k in options["scope"] if not sup[k]]
        head["index"] = i   # the section's number in the report, for its own filters/pages when some are left out
        out["sections"].append(head)
    return out


def statement_balances(report: Report, subject, period) -> dict | None:
    """D7: a statement's opening balance, money in, money out and closing balance for the period,
    added up from the account's own ledger (the investor's / broker's wallet entries; the
    provider's completed account entries) — and the balance held now, so a gap shows."""
    from decimal import Decimal

    from django.db.models import Case, DecimalField, F, Q as _Q, Sum, Value, When

    if subject is None or report.kind != "statement" or report.subject not in ("investor", "broker", "lp",
                                                                               "developer", "owner", "wallet"):
        return None
    from .datasets.base import _parse_dt

    start = _parse_dt(period.get("from")) if period else None
    end = _parse_dt(period.get("to"), end=True) if period else None
    money = DecimalField(max_digits=20, decimal_places=2)
    if report.subject == "lp":
        from apps.lp.models import LPTransaction

        from .datasets.markets import LP_COUNTED, LP_OUT

        # the entries its balance is made of: the completed ones, and a withdrawal that took the money when it
        # was requested and is not paid out yet — the same rows as the statement's "Account movements"
        qs = LPTransaction.objects.filter(LP_COUNTED, lp=subject)
        out_q, date = _Q(tx_type__in=LP_OUT), "created_at"
        now = subject.current_balance
        src = ("The provider's account entries: completed, and withdrawals holding the money until paid out.",
               "قيود حساب المزود: المكتملة، والسحوبات التي تحجز المبلغ حتى صرفه.")
    else:
        from apps.wallets.models import BalanceTransaction, UserBalance

        if report.subject == "wallet":   # M10-D: this wallet (one owner, one currency)
            bal = subject
            qs = BalanceTransaction.objects.filter(balance=bal, status="posted")
        else:
            user = subject if report.subject == "investor" else subject.user
            qs = BalanceTransaction.objects.filter(balance__user=user, status="posted")
            bal = UserBalance.objects.filter(user=user).first()
        out_q, date = _Q(entry_type="debit"), "created_at"
        now = bal.current_balance if bal else Decimal("0")
        src = ("The wallet's ledger entries.", "قيود دفتر المحفظة.")
    signed = Case(When(out_q, then=-F("amount")), default=F("amount"), output_field=money)
    inflow = Case(When(out_q, then=Value(0)), default=F("amount"), output_field=money)
    outflow = Case(When(out_q, then=F("amount")), default=Value(0), output_field=money)
    z = Decimal("0")

    def total(q, expr):
        return q.aggregate(v=Sum(expr))["v"] or z

    opening = total(qs.filter(**{f"{date}__lt": start}), signed) if start else z
    window = qs
    if start:
        window = window.filter(**{f"{date}__gte": start})
    if end:
        window = window.filter(**{f"{date}__lte": end})
    m_in, m_out = total(window, inflow), total(window, outflow)
    closing = opening + m_in - m_out
    ledger_now = total(qs, signed)
    q2 = Decimal("0.01")
    out = {"opening": str(opening.quantize(q2)), "money_in": str(m_in.quantize(q2)),
           "money_out": str(m_out.quantize(q2)), "closing": str(closing.quantize(q2)),
           "balance_now": str(Decimal(now or 0).quantize(q2)),
           "ledger_matches_balance": ledger_now.quantize(q2) == Decimal(now or 0).quantize(q2),
           "source_en": src[0], "source_ar": src[1]}
    if report.subject == "wallet":
        # M10-C1: what the owner can use now and what pending withdrawals hold — the ledger balance is the
        # available one (a withdrawal takes the money when requested and holds it until paid out)
        out.update(currency=bal.currency, available_now=str(Decimal(bal.current_balance or 0).quantize(q2)),
                   reserved_now=str(Decimal(bal.reserved or 0).quantize(q2)),
                   reserved_opening=str(_reserved_at(bal.user_id, start, before=True).quantize(q2)),
                   reserved_closing=str(_reserved_at(bal.user_id, end).quantize(q2)))
    return out


def _reserved_at(user_id, when, *, before=False):
    """M10-C1: what withdrawals held at a moment — requested by then and not yet paid out or failed by then
    (as linking.refresh_reserved holds them now). One paid out or failed with no time recorded is taken as
    no longer held. `before`: just before `when` (a period's opening); None → now."""
    from decimal import Decimal

    from django.db.models import Q as _Q, Sum
    from django.utils import timezone as _tz

    from apps.wallets.models import Withdrawal

    if when is None:
        if before:
            return Decimal("0")
        when = _tz.now()
    made = {"created_at__lt" if before else "created_at__lte": when}
    later = {"processed_at__gte" if before else "processed_at__gt": when}
    qs = Withdrawal.objects.filter(user_id=user_id, **made).filter(
        _Q(status__in=("pending", "processing")) | _Q(**later))
    return qs.aggregate(s=Sum("amount"))["s"] or Decimal("0")


def balances_meta(b: dict | None, lang) -> list:
    if not b:
        return []
    L = (lambda en, a: a if lang == "ar" else en)

    def money(v):  # 31305 → "31,305.00", as every other amount in the file reads
        from decimal import Decimal

        try:
            return f"{Decimal(str(v)):,.2f}"
        except Exception:
            return v

    cur = b.get("currency") or "USD"
    unit = L(f"({cur})", "(دولار)" if cur == "USD" else f"({cur})")
    rows = [(L(f"Opening balance {unit}", f"الرصيد الافتتاحي {unit}"), money(b["opening"])),
            (L(f"Money in {unit}", f"الوارد {unit}"), money(b["money_in"])),
            (L(f"Money out {unit}", f"الصادر {unit}"), money(b["money_out"])),
            (L(f"Closing balance {unit}", f"الرصيد الختامي {unit}"), money(b["closing"]))]
    if b.get("reserved_closing") is not None:
        rows += [(L(f"Reserved for withdrawals at opening {unit}", f"المحجوز لطلبات السحب في البداية {unit}"),
                  money(b["reserved_opening"])),
                 (L(f"Reserved for withdrawals at closing {unit}", f"المحجوز لطلبات السحب في النهاية {unit}"),
                  money(b["reserved_closing"]))]
    if b.get("available_now") is not None:
        rows += [(L(f"Available now {unit}", f"المتاح حالياً {unit}"), money(b["available_now"])),
                 (L(f"Reserved for withdrawals now {unit}", f"المحجوز لطلبات السحب حالياً {unit}"),
                  money(b["reserved_now"]))]
    if b.get("whole_account"):
        rows.append((L("Balances", "الأرصدة"), L("The whole account — not narrowed by the filters above.",
                                                  "للحساب كاملاً — لا تتأثر بعوامل التصفية أعلاه.")))
    if not b["ledger_matches_balance"]:
        rows.append((L("Note", "ملاحظة"), L(f"The ledger does not add up to the balance held now ({money(b['balance_now'])}).",
                                            f"مجموع القيود لا يساوي الرصيد الحالي ({money(b['balance_now'])}).")))
    return rows


def template_filters_text(config: dict, lang: str, grant=None) -> str:
    """A saved builder template's own filters and search, in words, for the file header (M13-C5)."""
    from .exports import _filter_text

    ar = lang == "ar"
    ds = ds_base.get(config["dataset"])
    parts = []
    for f in ds.filters:
        v = (config.get("filters") or {}).get(f.key)
        if v in (None, "", [], {}) or not ds_base.filter_usable(f, grant):
            continue
        parts.append(f"{f.ar if ar else f.en}: {_filter_text(f, v, ar)}")
    if config.get("q"):
        shown = config["q"] if grant is None or grant.column_mode("personal") == "raw" else "•••"
        parts.append(("بحث" if ar else "Search") + f": {shown}")
    return "; ".join(parts)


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


def section_rows(section: Section, grant, period, subject, job=None, lang=None, extra=None):
    """(title_en, title_ar, cols, rows, totals, params) for a file. In a breakdown, the bucket of
    records with no value is named ("Not set") instead of an empty cell."""
    ds = ds_base.get(section.dataset)
    params = section_params(section, period, subject, extra)
    if section.group_by:
        res = ds_base.group(ds, params, grant)
        if not res["by"]:
            # The screen shows this section empty for the role; the file says why instead of failing.
            from .datasets.base import Col

            msg = ("لا يمكن لدورك رؤية هذا التقسيم (يعتمد على بيانات تظهر لك مقنّعة)." if lang == "ar" else
                   "Your role cannot see this breakdown (it groups by data your role sees masked).")
            return (section.en or ds.en, section.ar or ds.ar, [(Col("note", "Note", "ملاحظة"), "raw")],
                    [{"note": msg}], {}, params)
        cols = _group_cols(ds, section, res["by"])
        totals = {} if section.no_totals else {k: v for k, v in res["totals"].items()}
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


def _meta(report_en, report_ar, period, subject, lang, subject_text="", filters_text="", as_of=False,
          include_test=False, at=None):
    ar = lang == "ar"
    L = (lambda en, a: a if ar else en)
    stamp = (at or timezone.localtime()).strftime("%Y-%m-%d %H:%M %Z")
    if as_of:
        # E18: every section is a current position — the requested period does not apply.
        now = stamp
        p = L(f"As of {now} (current position — the period does not apply)",
              f"في {now} (الموقف الحالي — لا تنطبق الفترة)")
    else:
        p = period_text(period["from"], period["to"], ar) if period else L("All dates", "كل الفترات")
    rows = [(L("Platform", "المنصة"), PLATFORM), (L("Report", "التقرير"), report_ar if ar else report_en),
            (L("Period", "الفترة"), p)]
    if subject is not None:
        rows.append((L("Subject", "الموضوع"), subject_text))
    rows.append((L("Filters", "عوامل التصفية"), filters_text or L("None", "لا يوجد")))
    data = (L("Every record of this subject", "كل سجلات صاحب الكشف") if subject is not None
            else L("Includes test data", "تشمل بيانات الاختبار") if include_test
            else L("Live data only (test data excluded)", "بيانات حية فقط (بدون بيانات الاختبار)"))
    rows += [(L("Data", "البيانات"), data),
             (L("Currencies", "العملات"), L("Amounts in USD (reporting currency)", "المبالغ بالدولار الأمريكي")),
             (L("Extracted", "تاريخ الاستخراج"), stamp)]
    return rows


def now_only(sections) -> bool:
    """True when no section of the report is filtered by the period (all current positions)."""
    return not any(s.use_period and ds_base.get(s.dataset).date_field for s in sections)


def build_report_file(report: Report | None, user, fmt, lang="en", period=None, subject_id=None,
                      template_config=None, title=None, job=None, options=None, at=None):
    """Bytes, file name, row count — the whole report (every section, every row)."""
    grant = export_grant(grant_for(user))
    period = kpis.resolve_period(period) if period else None
    if report is not None and report.kind == "kpis":
        return _kpi_pdf_or_xlsx(report, grant, period or kpis.resolve_period(None), fmt, lang, user)
    if report is not None and report.kind == "pack":
        raise ExportError("The funding pack is prepared in Funding & acquisition packs.")
    subject = subject_object(report, subject_id) if report is not None else None
    sections = report.sections if report is not None else (template_section(template_config),)
    if not report_allowed(report, grant, sections):
        raise ExportError("Your role cannot open this report.")
    name_en = title or (report.en if report else "Custom report")
    name_ar = title or (report.ar if report else "تقرير مخصص")
    options = clean_options(sections, options if report is not None else
                            {"scope": (template_config or {}).get("scope")})
    parts = [section_rows(s, grant, period, subject, job, lang, section_extra(options, i))
             for i, s in enumerate(sections) if section_included(options, i)]
    code = report.code if report is not None else ""
    # A grouped section prints its own group and measure columns, never a list's column choice.
    pdf_cols = [() if s.group_by else (s.pdf or PDF_COLUMNS.get((code, s.dataset), ()))
                for i, s in enumerate(sections) if section_included(options, i)]
    filters_text = options_text(sections, options, lang, grant)
    if report is None:   # a builder template: its own filters and search, and whether it shows test data
        filters_text = " · ".join(x for x in (template_filters_text(template_config, lang, grant), filters_text) if x)
    meta = _meta(name_en, name_ar, period, subject, lang,
                 subject_label(report, subject, grant, lang) if subject is not None else "",
                 filters_text, as_of=bool(period) and now_only(sections),
                 include_test=report is None and bool((template_config or {}).get("include_test")), at=at)
    if report is not None:
        bal = statement_balances(report, subject, period)
        if bal is not None:
            bal["whole_account"] = bool(options["scope"])
        meta += balances_meta(bal, lang)
    who = f"{user.email} ({grant.role_name_ar if lang == 'ar' else grant.role_name_en})"
    n = sum(len(p[3]) for p in parts)
    if fmt == "xlsx":
        data = _xlsx(parts, meta, lang, who)
    elif fmt == "csv":
        data = _csv(parts, meta, lang, who)
    elif fmt == "pdf":
        data = _pdf(parts, meta, lang, who, name_ar if lang == "ar" else name_en, pdf_cols)
    else:
        raise ExportError("Unknown file format.")
    stamp = timezone.localtime().strftime("%Y%m%d-%H%M")
    code = (report.code if report else "custom").lower()
    return data, f"capimax-brx-{code}-{stamp}.{fmt}", n


def _cellv(v, c, lang):
    if c.type == "date" and isinstance(v, str) and "T" in v:
        return v[:10]
    return _label(v, c, lang)


def _sheet_name(title: str) -> str:
    """Excel refuses : \\ / ? * [ ] in a sheet name (and more than 31 characters)."""
    for ch in ":\\/?*[]":
        title = title.replace(ch, " -" if ch == ":" else " ")
    title = " ".join(title.split())
    if len(title) > 28 and " (" in title and title.endswith(")"):   # "Arrears ageing (as of …)": the name
        title = title.rsplit(" (", 1)[0]
    if len(title) > 28:                            # cut at a word, never mid-word
        title = title[:28].rsplit(" ", 1)[0] if " " in title[:28] else title[:28]
    return title.strip(" '") or "Sheet"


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
    used = {first.title.lower()}
    for t_en, t_ar, cols, rows, totals, _p in parts:
        name = base = _sheet_name(t_ar if ar else t_en)
        n = 1
        while name.lower() in used:          # Excel compares sheet names case-blind
            n += 1
            name = f"{base[:24]}_{n}"
        used.add(name.lower())
        ws = wb.create_sheet(name)
        if ar:
            ws.sheet_view.rightToLeft = True
        ws.append([_header(c, lang) for c, _m in cols])
        for i in range(1, len(cols) + 1):
            cell = ws.cell(row=1, column=i)
            cell.fill, cell.font = head_fill, head_font
            cell.alignment = Alignment(vertical="center", wrap_text=True)
        for r in rows:
            ws.append([xl_value(r.get(c.key), c, lang) for c, _m in cols])
        if totals:
            ws.append([("الإجمالي" if ar else "Total") if i == 0 and c.key not in totals else
                       (_label(totals.get(c.key), c, lang) if c.key in totals else "") for i, (c, _m) in enumerate(cols)])
            for i in range(1, len(cols) + 1):
                ws.cell(row=ws.max_row, column=i).font = bold
        for i, (c, _m) in enumerate(cols, start=1):
            from openpyxl.utils import get_column_letter

            ws.column_dimensions[get_column_letter(i)].width = max(12, min(40, len(_header(c, lang)) + 6))
            xl_format(ws, i, c, 2)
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


def _pdf(parts, meta, lang, who, title, pdf_cols=None):
    from apps.reports import brand
    from apps.reports.doc_lang import doc_language

    fmt = {"money": "money", "int": "int", "percent": "pct", "date": "date", "datetime": "date"}
    with doc_language(lang):
        doc = brand.Doc(title=title, ref=brand.doc_ref("CC"), subtitle=PLATFORM)
        from .exports import pdf_summary_fields

        doc.summary(pdf_summary_fields([(k, v) for k, v in meta[2:]], who, lang), cols=3)
        for n, (t_en, t_ar, cols, rows, totals, _p) in enumerate(parts):
            doc.section(t_ar if lang == "ar" else t_en)
            keys = pdf_cols[n] if pdf_cols and n < len(pdf_cols) else ()
            # A section's own PDF columns (in their order) when it names them — only those the role
            # may see, as `cols` already is — else the first PDF_MAX_COLS.
            use = [x for k in keys for x in cols if x[0].key == k] or cols[:PDF_MAX_COLS]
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
            if len(use) < len(cols):
                doc.paragraph(f"يعرض الملف {len(use)} أعمدة من {len(cols)} — للأعمدة كاملة استخدم Excel."
                              if lang == "ar" else
                              f"This PDF shows {len(use)} of the {len(cols)} columns — use Excel for every column.")
        return doc.finish()


def _kpi_pdf_or_xlsx(report, grant, period, fmt, lang, user):
    ar = lang == "ar"
    values = [kpis.compute(kpis.BY_CODE[c], grant, period, "previous") for c in report.kpi_codes]
    texts = kpis.edited_texts()
    defs = {c: kpis.shown(kpis.BY_CODE[c], texts) for c in report.kpi_codes}
    who = f"{user.email} ({grant.role_name_ar if ar else grant.role_name_en})"
    name = report.ar if ar else report.en
    stamp = timezone.localtime().strftime("%Y%m%d-%H%M")
    unit_ar = {"money": "دولار", "percent": "%", "hours": "ساعة", "days": "يوم", "count": ""}
    unit_en = {"money": "USD", "percent": "%", "hours": "h", "days": "days", "count": ""}

    def fmt_v(v, unit):
        from .dashboard_file import num

        if v is None:
            return "—"
        # as every other file reads a figure: 330,614.44 — not 330614.44
        return f"{num(v, unit)} {(unit_ar if ar else unit_en)[unit]}".strip()

    # C5: platform, report, period, filters, data, currencies and extraction date — like every file
    head_meta = _meta(report.en, report.ar, period, None, lang)
    L_platform, L_report = ("المنصة", "التقرير") if ar else ("Platform", "Report")

    if fmt == "pdf":
        from apps.reports import brand
        from apps.reports.doc_lang import doc_language

        with doc_language(lang):
            doc = brand.Doc(title=name, ref=brand.doc_ref("CC"), subtitle=PLATFORM)
            doc.summary([(k, v) for k, v in head_meta if k not in (L_platform, L_report)]
                        + [("المستخرج" if ar else "Extracted by", who)], cols=2)
            doc.section("المؤشرات" if ar else "Indicators")
            cols = [brand.Col(key="code", header="الرمز" if ar else "Code", weight=0.6),
                    brand.Col(key="name", header="المؤشر" if ar else "Indicator", weight=2.2, wrap=True, max_lines=5),
                    brand.Col(key="value", header="القيمة" if ar else "Value", weight=1.2, align="right"),
                    brand.Col(key="prev", header="الفترة السابقة" if ar else "Previous period", weight=1.2, align="right"),
                    brand.Col(key="chg", header="التغير %" if ar else "Change %", weight=0.8, align="right")]
            def gone(v):   # M14-C3: unavailable, its reason under the name
                return v["value"] is None and v.get("unavailable_en")

            rows = [{"code": v["code"],
                     "name": (v["ar"] if ar else v["en"]) + (
                         f" — {(v.get('unavailable_ar') or v['unavailable_en']) if ar else v['unavailable_en']}"
                         if gone(v) else ""),
                     "value": ("غير متاح" if ar else "Unavailable") if gone(v) else fmt_v(v["value"], v["unit"]),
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
        cmp_ = v.get("compare") or {}
        na = "غير متاح" if ar else "Unavailable"
        # M14-C3: an unavailable figure says so with its reason — never an empty cell that reads as zero
        value = f"{na} — {(v.get('unavailable_ar') or v['unavailable_en']) if ar else v['unavailable_en']}" \
            if v["value"] is None and v.get("unavailable_en") else v["value"]
        return [v["code"], v["ar"] if ar else v["en"], value, (unit_ar if ar else unit_en)[v["unit"]] or
                ("عدد" if ar else "count"),
                na if cmp_.get("unavailable_en") else cmp_.get("value"), cmp_.get("change_pct"),
                d["definition_ar" if ar else "definition_en"], d["method_ar" if ar else "method_en"],
                d["source_ar" if ar else "source_en"]]

    if fmt == "csv":
        import csv

        buf = io.StringIO()
        w = csv.writer(buf)
        for k, v in head_meta:
            w.writerow([k, v])
        for row in (["المستخرج" if ar else "Extracted by", who], [], head):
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
    for k, v in head_meta:
        ws.append([k, v])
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
    """Next run time strictly after `after`: 07:00 UTC, or 00:00 UTC on the 1st for the month-end close
    (right as the month closes, so a current-position report reads the position at month end)."""
    now = timezone.localtime(after) if after else timezone.localtime()
    base = now.replace(hour=0 if frequency == "month_end" else 7, minute=0, second=0, microsecond=0)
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

from .jobs import enqueue, handler, on_done, on_failed, progress  # noqa: E402
from .models import ControlJob  # noqa: E402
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
        from django.db.models.functions import Lower

        # stored lower-cased; staff accounts may have capitals → compare case-insensitively
        for u in User.objects.annotate(_email_lc=Lower("email")).filter(_email_lc__in=emails):
            users[u.pk] = u
    needs_personal = template_needs_personal(schedule.template.config)
    out = []
    for u in users.values():
        g = grant_for(u)
        if g is None or g.level("export") == Access.NONE:
            continue
        if needs_personal and g.column_mode("personal") != "raw":
            continue   # a report narrowed to one person never goes to a role that may not filter by a person
        out.append(u)
    return out


def template_now_only(tpl) -> bool:
    """A saved template whose file reads current positions (the period does not apply): a library table
    report whose sections are all current positions, or a builder template over a source with no date.
    KPI reports and packs always report on their period."""
    if (tpl.config or {}).get("dataset"):
        return not ds_base.get(tpl.config["dataset"]).date_field
    r = BY_CODE.get(tpl.library_code) if tpl.library_code else None
    return bool(r and r.kind not in ("kpis", "pack") and r.sections and now_only(r.sections))


def template_needs_personal(config) -> bool:
    """A template narrowed to one person (scope 'party') may only be run by a role that sees personal data."""
    scope = (config or {}).get("scope")
    return bool(isinstance(scope, dict) and scope.get("party"))


def _schedule_period_words(job, lang) -> str:
    """'for 1–30 Nov 2026' — or, for a report of current positions, 'position as of <when it was built>'."""
    r = job.result or {}
    ar = lang == "ar"
    if r.get("as_of"):
        return (f"— الموقف في {r['as_of']} —" if ar else f"— position as of {r['as_of']} —")
    p = r.get("period") or {}
    return ("للفترة " if ar else "for ") + period_text(p.get("from"), p.get("to"), ar)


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
    lang = p.get("lang") or sched.language
    at = timezone.localtime()   # one time for the file's "as of" and the e-mail that announces it
    data, name, n = build_report_file(report, job.requested_by, sched.file_format, lang, at=at,
                                      period=period, subject_id=tpl.config.get("subject_id"),
                                      template_config=None if report else tpl.config, title=tpl.name, job=job,
                                      options=tpl.config if report else None)
    job.file.save(name, ContentFile(data), save=False)
    job.file_name = name
    job.row_count = n
    as_of = at.strftime("%Y-%m-%d %H:%M %Z") if template_now_only(tpl) else None
    # The ready e-mail is sent after the job is recorded as done by the run that owns it (on_done below).
    job.result = {"schedule": str(sched.pk), "template": str(tpl.pk), "report": tpl.library_code,
                  "format": sched.file_format, "period": period, "rows": n, "lang": lang, "as_of": as_of}
    audit.log_event(AuditLog.Action.EXPORT, target_type="control.report", target_id=str(tpl.pk),
                    target_label=tpl.name, actor=job.requested_by,
                    meta={"format": sched.file_format, "rows": n, "period": period, "scheduled": True,
                          "schedule": str(sched.pk), "job": str(job.pk)})
    ReportSchedule.objects.filter(pk=sched.pk).update(last_run_at=timezone.now())


@on_done("scheduled_report")
def _scheduled_report_ready(job):
    """E18: the e-mail is in the schedule's language, like the file it announces — sent once, by the run
    whose result was kept."""
    from apps.core.event_emails import send_event_email

    r = job.result or {}
    lang = r.get("lang") or "en"
    emailed = send_event_email(job.requested_by, "control_report_ready",
                               {"report": job.title, "period": _schedule_period_words(job, lang)}, lang=lang)
    job.result = {**r, "emailed": bool(emailed)}
    ControlJob.objects.filter(pk=job.pk).update(result=job.result)


@on_failed("scheduled_report")
def _scheduled_report_failed(job):
    """A scheduled report that could not be prepared is never silent: its recipient is told, with the way
    to send it again (the technical error stays on the job for the team)."""
    from apps.core.event_emails import send_event_email

    from .models import ReportSchedule

    sched = ReportSchedule.objects.filter(pk=(job.params or {}).get("schedule")).first()
    lang = sched.language if sched else "en"
    send_event_email(job.requested_by, "control_report_failed", {"report": job.title}, lang=lang)


def _notify_schedule_paused(s):
    """A schedule stopped because its owner lost access: the general managers and the owner are told,
    and it is in the audit log — never switched off silently."""
    from django.contrib.auth import get_user_model

    from apps.core.event_emails import send_event_email

    from . import audit
    from .models import AuditLog

    User = get_user_model()
    gms = User.objects.filter(Q(is_superuser=True) | Q(control_role__role__code="general_manager",
                                                      control_role__is_active=True), is_active=True)
    owner = s.created_by.email if s.created_by else ("موظف سابق" if s.language == "ar" else "a former staff member")
    for u in {u.pk: u for u in list(gms) + ([s.created_by] if s.created_by else [])}.values():
        send_event_email(u, "control_schedule_paused", {"report": s.template.name, "owner": owner}, lang=s.language)
    audit.log_event(AuditLog.Action.UPDATE, target_type="control.reportschedule", target_id=str(s.pk),
                    target_label=s.template.name, actor=None,
                    meta={"is_active": False, "reason": "owner lost access to figures or downloads"})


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
            g = grant_for(s.created_by) if s.created_by is not None else None
            if g is None or not g.can("numbers") or g.level("export") == "none":
                # The person who set it up lost access to figures or downloads: stop it instead of
                # sending data on in their name.
                s.is_active = False
                s.save(update_fields=["is_active"])
                transaction.on_commit(lambda s=s: _notify_schedule_paused(s))
                continue
            enqueue_schedule(s, now)
            s.next_run_at = next_run(s.frequency, now)
            s.save(update_fields=["next_run_at", "last_job"])


RECURRING.append(("report_schedules", _schedules_due, _enqueue_due_schedules))
