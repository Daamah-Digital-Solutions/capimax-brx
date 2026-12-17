"""Dataset registry. `load_all()` imports every dataset module once (registration side effect)."""
from __future__ import annotations

_LOADED = False

# Columns that identify a person or a counterparty but are not declared with a data category in
# their dataset — reviewed in one place so the masking rule (P-05) is easy to audit.
# (dataset, column) → category.  Wallet addresses and the transaction hashes of a person's own
# transfers count as personal data: a public explorer links them straight back to the holder.
SENSITIVE_COLUMNS = {
    ("approvals", "maker"): "personal", ("approvals", "checker"): "personal",
    ("exceptions", "assignee"): "personal", ("tickets", "assignee"): "personal",
    ("recon_runs", "by"): "personal", ("jobs", "by"): "personal",
    ("statement_lines", "description"): "personal",
    ("investors", "broker"): "personal",
    ("developers", "company"): "personal", ("owners", "company"): "personal",
    ("lps", "company"): "personal", ("partners", "company"): "personal",
    ("lp_deals", "lp"): "personal", ("lp_transactions", "lp"): "personal", ("lp_positions", "lp"): "personal",
    ("brokers", "license"): "personal",
    ("beneficiaries", "relationship"): "personal", ("family_accounts", "relationship"): "personal",
    ("wallets", "address"): "personal", ("holdings", "wallet"): "personal",
    ("chain_txs", "wallet"): "personal", ("chain_txs", "hash"): "personal",
    ("chain_txs", "counterparty"): "personal",   # M11: the other client's wallet, as masked as the first
    ("chain_wallets", "address"): "personal", ("transfers", "tx"): "personal",
    ("secondary_deals", "tx"): "personal", ("lp_deals", "tx"): "personal", ("lp_transactions", "hash"): "personal",
    ("withdrawals", "payout_ref"): "bank",
}


def _apply_categories(registry):
    for (key, col), category in SENSITIVE_COLUMNS.items():
        c = registry[key].col(col)
        if c is None:
            raise LookupError(f"SENSITIVE_COLUMNS: {key}.{col} does not exist")
        if not c.category:
            c.category = category


# Lists whose records are not shown by their own DF-01 reference: their business reference is already
# their first column (certificate number, ticket reference), or each row is another list's record seen
# from elsewhere (a referral is an investor), or a computed row (a snapshot line, a check result).
NO_OWN_REF = {"certificates", "tickets", "referrals", "snapshot_rows", "quality_results", "chain_reads"}


def _apply_refs(registry):
    """DF-01: every list of properties, parties, transactions and documents shows the record's stable
    reference first — the one search finds, files print and staff quote — and opens its record."""
    from ..refs import REF_SPEC, ref
    from .base import Col

    for key, ds in registry.items():
        if key in NO_OWN_REF or ds.col("ref") is not None:
            continue
        try:
            label = ds.base_queryset().model._meta.label_lower
        except Exception:      # a dataset not over one model
            continue
        if label not in REF_SPEC:
            continue
        ds.columns.insert(0, Col("ref", "Reference", "المرجع", type="ref", value=ref,
                                 link=(ds.entity, "pk") if ds.entity else None))


def load_all():
    global _LOADED
    if _LOADED:
        return
    from . import control, history, markets, parties, properties, registers, transactions  # noqa: F401
    from .base import REGISTRY

    _apply_categories(REGISTRY)
    _apply_refs(REGISTRY)
    _LOADED = True


def all_datasets():
    from .base import REGISTRY

    load_all()
    return REGISTRY
