"""Record profiles — every row in the panel opens a full page: all its fields (with the role's
masking), its public reference, the record it came from, and every related list (each one is
the same dataset the module screens use, pinned to this record — one definition, no drift)."""
from __future__ import annotations

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework.exceptions import NotFound, PermissionDenied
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



def _buyer_split_plan(deal):
    """The plan a part-of-plan deal gave its buyer: split from the deal's plan, for the same units, in the same
    sale (the plan is created a moment before the deal is completed). None when it cannot be told apart —
    e.g. the buyer since passed that plan on whole — so no section rather than another plan's installments."""
    from datetime import timedelta

    from apps.installments.models import InstallmentPlan

    if not (deal.plan_part and deal.plan_id and deal.buyer_id and deal.completed_at):
        return None
    pid = (InstallmentPlan.objects.filter(
        split_from_id=deal.plan_id, investor_id=deal.buyer_id, units_total=deal.token_amount,
        acquired_at__lte=deal.completed_at, acquired_at__gte=deal.completed_at - timedelta(minutes=5))
        .order_by("-acquired_at").values_list("pk", flat=True).first())
    return {"plan_id": str(pid)} if pid else None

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
        ("phases", "construction_phases", lambda p: {"property_id": p.pk}),
        ("milestones", "construction_milestones", lambda p: {"property_id": p.pk}),
        ("exceptions", "exceptions", lambda p: {"property_id": p.pk}),
        ("platform_ledger", "platform_ledger", lambda p: {"property_id": p.pk}),
    ],
    "project": [("properties", "properties", lambda o: {"project_id": o.pk}),
                # M05-C1: completion milestones of its properties
                ("phases", "construction_phases", lambda o: {"property__project_id": o.pk}),
                ("milestones", "construction_milestones", lambda o: {"property__project_id": o.pk})],
    # C9: their properties' sales and installments, what was credited to them, their wallet and payouts.
    "developer": [
        ("properties", "properties", lambda d: {"developer_account_id": d.pk}),
        ("projects", "projects", lambda d: {"developer_id": d.pk}),
        ("phases", "construction_phases", lambda d: {"property__developer_account_id": d.pk}),
        ("milestones", "construction_milestones", lambda d: {"property__developer_account_id": d.pk}),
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
        # M08-C3: the exit requests it bought, and what it sold — on the liquidity market and the secondary market
        ("deals", "lp_deals", lambda o: {"lp_id": o.pk}),
        ("lp_sold", "lp_deals", lambda o: {"seller_id": o.user_id}),
        ("sales", "secondary_deals", lambda o: {"seller_id": o.user_id}),
        ("purchases_secondary", "secondary_deals", lambda o: {"buyer_id": o.user_id}),
        ("positions", "lp_positions", lambda o: {"lp_id": o.pk}),
        ("transactions", "lp_transactions", lambda o: {"lp_id": o.pk}),
        # M08-C1: its wallets on the chain and their movements
        ("chain_wallets", "chain_wallets", lambda o: {"user_id": o.user_id}),
        ("chain_txs", "chain_txs", lambda o: {"wallet__user_id": o.user_id}),
        # the bank accounts on its user (a reselling provider's own units are paid to that wallet)
        ("bank_accounts", "bank_accounts", lambda o: {"user_id": o.user_id}),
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
        # M11-T: the buyer's holding of the property now, and every chain movement of it in their wallet —
        # the issue of a resale or a gift is the deal's or the transfer's, not the purchase's
        ("holdings", "holdings", lambda o: {"wallet__user_id": o.user_id, "property_id": o.property.slug}),
        ("holder_chain_txs", "chain_txs", lambda o: {"wallet__user_id": o.user_id, "property_slug": o.property.slug}),
    ],
    # M11-S2: a contract → its chain movements, the holders and what the chain holds for them, the certificates
    # of its property, and the differences found on it
    "contract": [
        ("chain_txs", "chain_txs", lambda o: {"property_slug": o.property.slug}),
        ("holdings", "holdings", lambda o: {"property_id": o.property.slug}),
        ("chain_reads", "chain_reads", lambda o: {"property_slug": o.property.slug}),
        ("certificates", "certificates", lambda o: {"property_id": o.property_id}),
        ("exceptions", "exceptions", lambda o: {"subject_type": "properties.tokenmetadata", "subject_id": str(o.pk)}),
        ("property_diffs", "exceptions", lambda o: {"property_id": o.property_id, "kind": "ownership_diff"}),
    ],
    # M11-T: a certificate → its purchase or transfer → the chain movements that issued its units → the holding now
    "certificate": [
        ("purchase", "purchases", lambda o: {"pk": o.investment_id} if o.investment_id else None),
        ("transfer", "transfers", lambda o: {"pk": o.transfer_id} if o.transfer_id else None),
        ("issue_txs", "chain_txs", lambda o: _certificate_issue(o)),
        ("holder_chain_txs", "chain_txs", lambda o: {"wallet__user_id": o.user_id, "property_slug": o.property.slug}
         if o.property_id else None),
        ("holdings", "holdings", lambda o: {"wallet__user_id": o.user_id, "property_id": o.property.slug}
         if o.property_id else None),
    ],
    "payment": [("events", "gateway_events", lambda o: {"payment_id": o.pk}),
                ("wallet_entries", "wallet_entries", lambda o: {"source_type": "payments.payment", "source_id": str(o.pk)}),
                ("exceptions", "exceptions", lambda o: {"of_payment": str(o.pk)})],
    "deposit": [("payments", "payments", lambda o: {"deposit_id": o.pk}), *_trace("wallets.deposit", chain=False),
                ("bank_lines", "statement_lines", lambda o: {"matched_type": "wallets.deposit", "matched_id": str(o.pk)})],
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
        ("chain_reads", "chain_reads", lambda o: {"wallet_id": o.pk}),
        ("chain_txs", "chain_txs", lambda o: {"wallet_id": o.pk}),
    ],
    # M10-C4/C5: the wallet's money entries, and apart from them its owner's digital side — the units held,
    # the same units as read on the blockchain, and the chain transactions of its blockchain wallet
    "wallet": [("entries", "wallet_entries", lambda o: {"balance_id": o.pk}),
               ("holdings", "holdings", lambda o: {"wallet__user_id": o.user_id}),
               ("chain_reads", "chain_reads", lambda o: {"wallet__user_id": o.user_id}),
               ("chain_txs", "chain_txs", lambda o: {"wallet__user_id": o.user_id})],
    # M08-T: the request → the provider's entries it produced (purchase, fee share; a reselling provider's sale)
    # → the units moved: the provider's position and both sides' holdings of the property now
    "lp_deal": [
        ("lp_entries", "lp_transactions", lambda o: {"source_type": "lp.lpmarketlisting", "source_id": str(o.pk)}),
        ("positions", "lp_positions", lambda o: {"listing_id": o.pk}),
        ("lp_holding", "holdings",
         lambda o: {"wallet__user_id": o.lp.user_id, "property_id": o.property_id} if o.lp_id and o.lp.user_id else None),
        ("seller_holding", "holdings", lambda o: {"wallet__user_id": o.seller_id, "property_id": o.property_id}),
        ("plan_installments", "installments", lambda o: {"plan_id": o.plan_id} if o.plan_id else None),
        *_trace("lp.lpmarketlisting"),
    ],
    # M07-C6: the deal in the ownership register — what the seller and the buyer hold of the property now;
    # M07-C5: an installment position's plan, whose installments the buyer took over
    "secondary_deal": [
        ("seller_holding", "holdings", lambda o: {"wallet__user_id": o.seller_id, "property_id": o.property_id}),
        ("buyer_holding", "holdings",
         lambda o: {"wallet__user_id": o.buyer_id, "property_id": o.property_id} if o.buyer_id else None),
        ("plan_installments", "installments", lambda o: {"plan_id": o.plan_id} if o.plan_id else None),
        # a part of a plan: the buyer's share became a plan of its own, split from the seller's
        ("buyer_plan_installments", "installments", _buyer_split_plan),
        # a reselling provider's units: its sale and its share of the fee, in its account
        ("lp_entries", "lp_transactions",
         lambda o: {"source_type": "secondary_market.secondarymarketlisting", "source_id": str(o.pk)}),
        *_trace("secondary_market.secondarymarketlisting"),
    ],
    "transfer": [("certificates", "certificates", lambda o: {"transfer_id": o.pk}),
                 *_trace("transfers.unittransfer")],
    # M12-C2: each after-sales record opens what it is linked to
    "installment": [("payments", "payments", lambda o: {"installment_payment_id": o.pk}),
                    *_trace("installments.installmentpayment", chain=False)],
    "payout": [*_trace("distributions.distributionpayout", chain=False)],
    "claim": [("estate_transfers", "transfers", lambda o: {"estate_claim_id": o.pk}),
              ("holder_holdings", "holdings", lambda o: {"wallet__user_id": o.holder_id}),
              ("holder_beneficiaries", "beneficiaries", lambda o: {"holder_id": o.holder_id}),
              ("holder_certificates", "certificates", lambda o: {"user_id": o.holder_id})],
    "family": [("transfers", "transfers", lambda o: {"family_account_id": o.pk})],
    "beneficiary": [("holder_beneficiaries", "beneficiaries", lambda o: {"holder_id": o.holder_id}),
                    ("holder_claims", "estate_claims", lambda o: {"holder_id": o.holder_id})],
    "ticket": [("requester_tickets", "tickets", lambda o: {"user_id": o.user_id})],
}


# Two sections of one profile can read the same list (sold / bought, sent / received): their
# own titles keep them apart.
def _certificate_issue(cert):
    """M11-T: the blockchain transaction that put a certificate's units in its holder's wallet. A unit transfer
    (gift, family, estate) is checked first — its certificate also carries the cost record the transfer
    wrote. Units bought on a market moved in the deal, under the holder's own movements: no issue here."""
    from apps.investments.models import PLAN_SPLIT_METHOD, RESALE_PAYMENT_METHODS

    if cert.transfer_id:
        return {"source_type": "transfers.unittransfer", "source_id": str(cert.transfer_id),
                "wallet__user_id": cert.user_id}
    if cert.investment_id and cert.investment.payment_method not in (*RESALE_PAYMENT_METHODS, PLAN_SPLIT_METHOD):
        return {"source_type": "investments.investment", "source_id": str(cert.investment_id)}
    return None


SECTION_TITLES = {
    # M12
    "estate_transfers": ("Transfers of the estate", "تحويلات التركة"),
    "holder_holdings": ("The holder's units", "وحدات الحائز"),
    "holder_beneficiaries": ("The holder's beneficiaries", "مستفيدو الحائز"),
    "holder_certificates": ("The holder's certificates", "شهادات الحائز"),
    "holder_claims": ("Inheritance claims on the holder", "مطالبات الميراث على الحائز"),
    "requester_tickets": ("The requester's requests", "طلبات مقدم الطلب"),
    # M11-T
    "holder_chain_txs": ("Blockchain movements of these units (buyer's wallet)", "حركات هذه الوحدات على البلوكشين (محفظة المشتري)"),
    "issue_txs": ("The transaction that issued its units", "المعاملة التي أصدرت وحداتها"),
    "property_diffs": ("Ownership differences on this property (contract and wallets, resolved included)",
                       "فروقات الملكية على هذا العقار (العقد والمحافظ، شاملة المحلولة)"),
    "purchase": ("The purchase it certifies", "عملية الشراء التي تثبتها"),
    "transfer": ("The unit transfer it certifies", "تحويل الوحدات الذي تثبته"),
    "documents": ("Documents & verification", "المستندات والتحقق"),   # M03-C1
    "bank_lines": ("Bank statement lines matched to it", "حركات كشف الحساب المطابقة له"),
    "sales": ("Sold on the secondary market", "المباع في السوق الثانوي"),
    "purchases_secondary": ("Bought on the secondary market", "المشترى من السوق الثانوي"),
    "seller_holding": ("The seller's holding of the property now", "حيازة البائع من العقار الآن"),
    "buyer_holding": ("The buyer's holding of the property now", "حيازة المشتري من العقار الآن"),
    "plan_installments": ("Installments of the plan sold, as they stand now", "أقساط الخطة المباعة كما هي الآن"),
    "buyer_plan_installments": ("The buyer's installments taken from this plan", "أقساط المشتري المنقولة من هذه الخطة"),
    "deals": ("Exit requests it bought", "طلبات التخارج التي اشتراها"),
    "lp_sold": ("Sold on the liquidity market", "المباع في سوق السيولة"),
    "lp_entries": ("Liquidity provider account entries it produced", "قيود حسابات مزودي السيولة الناتجة عنه"),
    "lp_holding": ("The provider's holding of the property now", "حيازة المزود من العقار الآن"),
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
        if not ds_base.allowed(ds, g):      # e.g. an audit entry, for a role that cannot read the trail
            raise PermissionDenied("Your role cannot open this list.")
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
            pins = pin(obj)
            if pins is None:      # not applicable to this record (e.g. no buyer yet, no installment plan)
                continue
            sections.append(section_summary(g, key, all_datasets()[dkey], pins))
        if ds_base.allowed(all_datasets()["audit"], g):     # the record's own history, for roles that read the trail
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
            "chain": row.get("_chain"),
        })
