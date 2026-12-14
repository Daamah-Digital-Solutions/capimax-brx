"""DF-01 — the meaning of the reference each list of records shows first (added to every list whose
records have one): what it identifies and how it is built."""
from __future__ import annotations


def _uuid(prefix: str, what_en: str, what_ar: str) -> tuple[str, str, str, str]:
    return (
        f"The {what_en}'s permanent reference ({prefix}-…), the same on every screen, in files and in search.",
        f"المرجع الدائم {what_ar} ({prefix}-…)، وهو نفسه في كل الشاشات والملفات والبحث.",
        f"Built from the record's own identifier: {prefix}- followed by the first 12 characters of its internal ID, "
        "so it never changes.",
        f"يُبنى من المعرّف الداخلي للسجل: البادئة {prefix}- يليها أول 12 حرفاً من ذلك المعرّف، لذلك لا يتغير أبداً.",
    )


def _number(prefix: str, what_en: str, what_ar: str) -> tuple[str, str, str, str]:
    return (
        f"The {what_en}'s permanent reference ({prefix}-…), the same on every screen, in files and in search.",
        f"المرجع الدائم {what_ar} ({prefix}-…)، وهو نفسه في كل الشاشات والملفات والبحث.",
        f"Built from the record's own number: {prefix}- followed by that number (e.g. {prefix}-413), so it never "
        "changes.",
        f"يُبنى من رقم السجل نفسه: البادئة {prefix}- يليها ذلك الرقم (مثل {prefix}-413)، لذلك لا يتغير أبداً.",
    )


FIELDS = {
    "audit.ref": _number("AUD", "audit entry", "لقيد التدقيق"),
    "access_log.ref": _number("AUD", "audit entry", "لقيد التدقيق"),
    "recon_runs.ref": _uuid("RCN", "reconciliation run", "لعملية المطابقة"),
    "gateway_events.ref": _uuid("EVT", "gateway event", "لحدث بوابة الدفع"),
    "platform_ledger.ref": _uuid("PLE", "platform ledger entry", "لقيد دفتر المنصة"),
    "platform_accounts.ref": _uuid("PBA", "platform bank account", "للحساب البنكي للمنصة"),
    "statement_lines.ref": _uuid("BSL", "bank statement line", "لحركة كشف الحساب"),
    "documents.ref": _uuid("DOC", "archived document", "للمستند المؤرشف"),
    "jobs.ref": _uuid("JOB", "background job", "للمهمة الخلفية"),
    "dictionary.ref": _number("DIC", "dictionary entry", "لبند القاموس"),
    "fx_rates.ref": _number("FXR", "exchange rate", "لسعر الصرف"),
    "wallets.ref": _uuid("BAL", "client wallet", "لمحفظة العميل"),
    "chain_txs.ref": _uuid("CTX", "blockchain transaction", "لمعاملة البلوكشين"),
    "bank_accounts.ref": _uuid("BNK", "registered bank account", "للحساب البنكي المسجل"),
    "chain_wallets.ref": _uuid("WAL", "blockchain wallet", "لمحفظة البلوكشين"),
    "lp_positions.ref": _uuid("LPH", "liquidity provider position", "لمركز مزود السيولة"),
    "broker_leads.ref": _uuid("LED", "broker referral", "لإحالة الوسيط"),
    "prices.ref": _number("PRC", "unit price", "لسعر الوحدة"),
    "property_documents.ref": _number("PDC", "property document", "لمستند العقار"),
    "valuations.ref": _number("VAL", "valuation", "للتقييم"),
    "rent_periods.ref": _uuid("RNT", "rent period", "لفترة الإيجار"),
    "contracts.ref": _number("CTR", "smart contract record", "لسجل العقد الذكي"),
}
