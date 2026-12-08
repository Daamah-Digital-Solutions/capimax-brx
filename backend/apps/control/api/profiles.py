"""Record profiles — every row in the panel opens a full page: all its fields (with the role's
masking), its public reference, the record it came from, and every related list (each one is
the same dataset the module screens use, pinned to this record — one definition, no drift)."""
from __future__ import annotations

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from .. import audit, refs
from ..datasets import all_datasets
from ..datasets import base as ds_base
from ..models import AuditLog
from .common import ControlView

# entity → its primary dataset (several datasets can share an entity, e.g. referrals are investors)
ENTITY_OVERRIDES = {"investor": "investors", "investment": "purchases", "audit": "audit"}

TITLE_KEYS = ("name", "company", "email", "number", "reference", "subject", "title", "label", "address", "ref")

PARTY_ENTITIES = ("investor", "developer", "owner", "broker", "lp", "partner")


def entity_dataset(entity: str):
    datasets = all_datasets()
    key = ENTITY_OVERRIDES.get(entity)
    if key:
        return datasets[key]
    for ds in datasets.values():
        if ds.entity == entity:
            return ds
    return None


def _audit(label):
    return lambda o: {"target_type": label, "target_id": str(o.pk)}


# entity → [(section key, dataset, pin(obj) → dict)]; titles come from the dataset itself.
def _trace(label, chain=True):
    """D9: the wallet entries (and chain movements) a record produced, and the exceptions raised on it."""
    out = [("wallet_entries", "wallet_entries", lambda o: {"source_type": label, "source_id": str(o.pk)})]
    if chain:
        out.append(("chain_txs", "chain_txs", lambda o: {"source_type": label, "source_id": str(o.pk)}))
    out.append(("exceptions", "exceptions", lambda o: {"subject_type": label, "subject_id": str(o.pk)}))
    return out


RELATED = {
    "investor": [
        ("purchases", "purchases", lambda u: {"user_id": u.pk}),
        ("plans", "installment_plans", lambda u: {"investor_id": u.pk}),
        ("installments", "installments", lambda u: {"held_by_id": u.pk}),
        ("holdings", "holdings", lambda u: {"wallet__user_id": u.pk}),
        ("certificates", "certificates", lambda u: {"user_id": u.pk}),
        ("wallets", "wallets", lambda u: {"user_id": u.pk}),
        ("wallet_entries", "wallet_entries", lambda u: {"balance__user_id": u.pk}),
        ("deposits", "deposits", lambda u: {"user_id": u.pk}),
        ("withdrawals", "withdrawals", lambda u: {"user_id": u.pk}),
        ("payouts", "distribution_payouts", lambda u: {"user_id": u.pk}),
        ("sales", "secondary_deals", lambda u: {"seller_id": u.pk}),
        ("purchases_secondary", "secondary_deals", lambda u: {"buyer_id": u.pk}),
        ("lp_sales", "lp_deals", lambda u: {"seller_id": u.pk}),
        ("transfers_sent", "transfers", lambda u: {"sender_id": u.pk}),
        ("transfers_in", "transfers", lambda u: {"recipient_id": u.pk}),
        ("bank_accounts", "bank_accounts", lambda u: {"user_id": u.pk}),
        ("chain_wallets", "chain_wallets", lambda u: {"user_id": u.pk}),
        ("chain_txs", "chain_txs", lambda u: {"wallet__user_id": u.pk}),
        ("beneficiaries", "beneficiaries", lambda u: {"holder_id": u.pk}),
        ("family", "family_accounts", lambda u: {"investor_id": u.pk}),
        ("estate_claims", "estate_claims", lambda u: {"holder_id": u.pk}),
        ("documents", "documents", lambda u: {"party_user_id": u.pk}),
        ("tickets", "tickets", lambda u: {"user_id": u.pk}),
        ("exceptions", "exceptions", lambda u: {"party_id": u.pk}),
        ("platform_ledger", "platform_ledger", lambda u: {"party_id": u.pk}),
    ],
    "property": [
        ("purchases", "purchases", lambda p: {"property_id": p.pk}),
        ("plans", "installment_plans", lambda p: {"property_id": p.pk}),
        ("installments", "installments", lambda p: {"plan__property_id": p.pk}),   # C5: overdue ones too
        ("holdings", "holdings", lambda p: {"property_id": p.slug}),
        ("owners", "owners", lambda p: {"property_links__property_id": p.pk}),
        ("certificates", "certificates", lambda p: {"property_id": p.pk}),
        ("prices", "prices", lambda p: {"property_id": p.pk}),
        ("valuations", "valuations", lambda p: {"property_id": p.pk}),
        ("insurance", "insurance", lambda p: {"property_id": p.pk}),
        ("property_documents", "property_documents", lambda p: {"property_id": p.pk}),
        ("rent_periods", "rent_periods", lambda p: {"property_id": p.pk}),
        ("distributions", "distributions", lambda p: {"property_id": p.slug}),
        ("payouts", "distribution_payouts", lambda p: {"distribution__property_id": p.slug}),
        ("secondary", "secondary_deals", lambda p: {"property_id": p.slug}),
        ("lp_deals", "lp_deals", lambda p: {"property_id": p.slug}),
        ("lp_positions", "lp_positions", lambda p: {"property_id": p.slug}),
        ("transfers", "transfers", lambda p: {"property_slug": p.slug}),
        ("commissions", "commissions", lambda p: {"property_slug": p.slug}),
        ("contracts", "contracts", lambda p: {"property_id": p.pk}),
        ("leads", "broker_leads", lambda p: {"property_id": p.pk}),
        ("exceptions", "exceptions", lambda p: {"property_id": p.pk}),
        ("platform_ledger", "platform_ledger", lambda p: {"property_id": p.pk}),
    ],
    "project": [("properties", "properties", lambda o: {"project_id": o.pk})],
    # C9: their properties' sales and installments, what was credited to them, their wallet and payouts.
    "developer": [
        ("properties", "properties", lambda d: {"developer_account_id": d.pk}),
        ("projects", "projects", lambda d: {"developer_id": d.pk}),
        ("purchases", "purchases", lambda d: {"property__developer_account_id": d.pk}),
        ("installments", "installments", lambda d: {"plan__property__developer_account_id": d.pk}),
        ("platform_ledger", "platform_ledger", lambda d: {"party_id": d.user_id}),
        ("wallet_entries", "wallet_entries", lambda d: {"balance__user_id": d.user_id}),
        ("withdrawals", "withdrawals", lambda d: {"user_id": d.user_id}),
        ("documents", "documents", lambda d: {"party_user_id": d.user_id}),
    ],
    "owner": [
        ("properties", "properties", lambda o: {"owner_links__owner_id": o.pk}),
        ("purchases", "purchases", lambda o: {"property__owner_links__owner_id": o.pk}),
        ("installments", "installments", lambda o: {"plan__property__owner_links__owner_id": o.pk}),
        ("platform_ledger", "platform_ledger", lambda o: {"party_id": o.user_id}),
        ("wallet_entries", "wallet_entries", lambda o: {"balance__user_id": o.user_id}),
        ("withdrawals", "withdrawals", lambda o: {"user_id": o.user_id}),
        ("listings", "listing_requests", lambda o: {"submitter_id": o.user_id}),
        ("documents", "documents", lambda o: {"party_user_id": o.user_id}),
    ],
    "partner": [("documents", "documents", lambda o: {"party_user_id": o.user_id})],
    "broker": [
        ("commissions", "commissions", lambda b: {"broker_id": b.pk}),
        ("referrals", "referrals", lambda b: {"referred_by_broker_id": b.pk}),
        ("leads", "broker_leads", lambda b: {"broker_id": b.pk}),
        ("withdrawals", "withdrawals", lambda b: {"user_id": b.user_id}),
        ("documents", "documents", lambda b: {"party_user_id": b.user_id}),
    ],
    "lp": [
        ("deals", "lp_deals", lambda o: {"lp_id": o.pk}),
        ("positions", "lp_positions", lambda o: {"lp_id": o.pk}),
        ("transactions", "lp_transactions", lambda o: {"lp_id": o.pk}),
        ("documents", "documents", lambda o: {"party_user_id": o.user_id}),
    ],
    "plan": [
        ("installments", "installments", lambda o: {"plan_id": o.pk}),
        ("purchases", "purchases", lambda o: {"installment_plan_id": o.pk}),
        ("transfers", "transfers", lambda o: {"plan_id": o.pk}),
        ("secondary", "secondary_deals", lambda o: {"plan_id": o.pk}),
        ("lp_deals", "lp_deals", lambda o: {"plan_id": o.pk}),
    ],
    "investment": [
        ("payments", "payments", lambda o: {"investment_id": o.pk}),
        ("certificates", "certificates", lambda o: {"investment_id": o.pk}),
        ("commissions", "commissions", lambda o: {"investment_id": o.pk}),
        *_trace("investments.investment"),
    ],
    "payment": [("events", "gateway_events", lambda o: {"payment_id": o.pk}), *_trace("payments.payment", chain=False)],
    "deposit": [("payments", "payments", lambda o: {"deposit_id": o.pk}), *_trace("wallets.deposit", chain=False)],
    "withdrawal": [("commissions", "commissions", lambda o: {"paid_via_withdrawal_id": o.pk}),
                   *_trace("wallets.withdrawal", chain=False),
                   ("bank_lines", "statement_lines", lambda o: {"matched_type": "wallets.withdrawal",
                                                                "matched_id": str(o.pk)})],
    "distribution": [
        ("payouts", "distribution_payouts", lambda o: {"distribution_id": o.pk}),
        ("rent_periods", "rent_periods", lambda o: {"distribution_id": o.pk}),
    ],
    "recon_run": [("exceptions", "exceptions", lambda o: {"last_run_id": o.pk})],
    "platform_account": [
        ("statement", "statement_lines", lambda o: {"account_id": o.pk}),
        ("deposits", "deposits", lambda o: {"platform_account_id": o.pk}),
        ("withdrawals", "withdrawals", lambda o: {"platform_account_id": o.pk}),
        ("lp_transactions", "lp_transactions", lambda o: {"platform_account_id": o.pk}),
    ],
    "chain_wallet": [
        ("holdings", "holdings", lambda o: {"wallet_id": o.pk}),
        ("chain_txs", "chain_txs", lambda o: {"wallet_id": o.pk}),
    ],
    "wallet": [("entries", "wallet_entries", lambda o: {"balance_id": o.pk})],
    "lp_deal": [("positions", "lp_positions", lambda o: {"listing_id": o.pk}), *_trace("lp.lpmarketlisting")],
    "secondary_deal": [*_trace("secondary_market.secondarymarketlisting")],
    "transfer": [("certificates", "certificates", lambda o: {"transfer_id": o.pk})],
}


# Two sections of one profile can read the same list (sold / bought, sent / received): their
# own titles keep them apart.
SECTION_TITLES = {
    "documents": ("Documents & verification", "المستندات والتحقق"),   # M03-C1
    "bank_lines": ("Bank statement lines matched to it", "حركات كشف الحساب المطابقة له"),
    "sales": ("Sold on the secondary market", "المباع في السوق الثانوي"),
    "purchases_secondary": ("Bought on the secondary market", "المشترى من السوق الثانوي"),
    "lp_sales": ("Exit requests — sold or offered to liquidity providers",
                 "طلبات التخارج — المباع أو المعروض لمزودي السيولة"),
    "transfers_sent": ("Transfers & gifts sent", "التحويلات والهدايا المرسلة"),
    "transfers_in": ("Transfers & gifts received", "التحويلات والهدايا المستلمة"),
    "audit": ("Audit trail", "سجل التدقيق"),
}

def _fetch(ds, pk):
    try:
        return ds.queryset(profile=True).filter(pk=pk).first()
    except (ValueError, TypeError, DjangoValidationError):
        return None


def resolve_target(entity: str, rid: str):
    """(dataset, object, resolved_from) for a link target; aliases follow other keys."""
    if entity == "source":
        # D9: any record named by "<model label>:<id>" (an exception's subject, a statement line's match)
        label, _, sid = (rid or "").partition(":")
        from .core import dataset_for_label
        ds = dataset_for_label(label) if label and sid else None
        obj = _fetch(ds, sid) if ds else None
        return (ds, obj, None) if obj else None
    if entity in ("record", "chain_record"):
        # A wallet entry / a chain movement → the business record it belongs to (C8).
        own_key, own_entity = ("wallet_entries", "entry") if entity == "record" else ("chain_txs", "chain_tx")
        entry = _fetch(all_datasets()[own_key], rid)
        if entry is None:
            return None
        from .core import dataset_for_label
        ds = dataset_for_label(entry.source_type) if entry.source_type else None
        obj = _fetch(ds, entry.source_id) if ds else None
        if obj is None:
            ds, obj = all_datasets()[own_key], entry
        return ds, obj, {"entity": own_entity, "id": str(entry.pk), "ref": refs.ref(entry)}
    if entity == "property_slug":
        ds = all_datasets()["properties"]
        obj = ds.queryset(profile=True).filter(slug=rid).first() if rid else None
        return (ds, obj, None) if obj else None
    if entity.endswith("_user") and entity[:-5] in PARTY_ENTITIES and entity != "investor_user":
        # a party reached by its user account (a document's party, a property's submitter)
        ds = entity_dataset(entity[:-5])
        try:
            obj = ds.queryset(profile=True).filter(user_id=rid).first()
        except (ValueError, TypeError, DjangoValidationError):
            obj = None
        if obj is None:  # a submitter without an owner account → their investor profile
            ds = all_datasets()["investors"]
            obj = _fetch(ds, rid)
        return (ds, obj, None) if obj else None
    ds = entity_dataset(entity)
    if ds is None:
        return None
    obj = _fetch(ds, rid)
    return (ds, obj, None) if obj else None


def _source_link(obj):
    st, sid = getattr(obj, "source_type", ""), getattr(obj, "source_id", "")
    if not (st and sid):
        return None
    from .core import dataset_for_label
    ds = dataset_for_label(st)
    if ds is None:
        return None
    target = _fetch(ds, sid)
    return {"entity": ds.entity, "id": str(sid), "dataset": ds.key,
            "ref": refs.ref(target) if target else "", "exists": target is not None}


def section_summary(grant, key, ds, pin):
    res = ds_base.query(ds, {"pin": pin, "page_size": 1, "include_test": True}, grant)
    title = SECTION_TITLES.get(key)
    return {"key": key, "dataset": ds.key, "en": title[0] if title else ds.en, "ar": title[1] if title else ds.ar,
            "module": ds.module,
            "pin": {k: str(v) for k, v in pin.items()}, "total": res["total"], "totals": res["totals"]}


class ProfileView(ControlView):
    def get(self, request, entity, rid):
        found = resolve_target(entity, rid)
        if not found:
            raise NotFound("Record not found.")
        ds, obj, resolved_from = found
        g = self.grant
        cols = ds_base.visible_columns(ds, g, [c.key for c in ds.columns])
        row = ds_base.render_row(ds, obj, cols)
        meta = {c["key"]: c for c in ds.meta(g)["columns"]}
        fields = []
        for c, mode in cols:
            m = meta.get(c.key, {})
            fields.append({"key": c.key, "en": c.en, "ar": c.ar, "type": c.type, "value": row.get(c.key),
                           "masked": mode == "masked", "category": c.cap,
                           "choices": m.get("choices") or {}, "link": row["_links"].get(c.key),
                           "currency": (row.get("_ccy") or {}).get(c.key),
                           "drill": (row.get("_drills") or {}).get(c.key),
                           "description_en": c.description_en, "description_ar": c.description_ar})
        ent = ds.entity
        label = obj._meta.label_lower
        sections = []
        for key, dkey, pin in RELATED.get(ent, []):
            rds = all_datasets()[dkey]
            sections.append(section_summary(g, key, rds, pin(obj)))
        sections.append(section_summary(g, "audit", all_datasets()["audit"], _audit(label)(obj)))
        by_key = {f["key"]: f["value"] for f in fields}
        title = None
        if ds.title_col and by_key.get(ds.title_col) not in (None, "", "•••"):
            v = str(by_key[ds.title_col])
            ch = (next((f["choices"] for f in fields if f["key"] == ds.title_col), None) or {}).get(v)
            title = (ch[1] if self.lang() == "ar" else ch[0]) if ch else v.replace("_", " ").capitalize()
        title = title or next((by_key[k] for k in TITLE_KEYS if by_key.get(k)), None) or refs.ref(obj)
        if ent in PARTY_ENTITIES and g.column_mode("personal") == "raw":
            audit.log_event(AuditLog.Action.VIEW_SENSITIVE, target=obj, actor=request.user,
                            meta={"screen": "profile", "entity": ent})
        return Response({
            "entity": ent, "dataset": ds.key, "dataset_en": ds.en, "dataset_ar": ds.ar, "module": ds.module,
            "id": row["_id"], "ref": refs.ref(obj), "title": title, "fields": fields,
            "source": _source_link(obj), "resolved_from": resolved_from, "sections": sections,
        })
