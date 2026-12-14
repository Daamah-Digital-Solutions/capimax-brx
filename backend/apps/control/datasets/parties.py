"""Parties: investors, developers, owners, brokers, liquidity providers, partners (M02, M05, M06, M08)."""
from __future__ import annotations

from django.db.models import (CharField, DecimalField, Exists, ExpressionWrapper, F, IntegerField, OuterRef, Q, Subquery,
                              Value)
from django.db.models.functions import Coalesce, NullIf

from apps.broker.models import BrokerCommission, BrokerLead, BrokerProfile
from apps.control.models import ArchivedDocument, Project, PropertyOwnerLink
from apps.properties.models import Property
from apps.core.models import Profile, User
from apps.developer.models import DeveloperProfile
from apps.investments.models import PLAN_SPLIT_METHOD, RESALE_PAYMENT_METHODS, Investment
from apps.kyc.models import UserKYC
from apps.lp.models import LiquidityProvider
from apps.owner.models import OwnerProfile
from apps.partners.models import PartnerProfile
from apps.distributions.models import DistributionPayout
from apps.wallets.models import OwnershipToken

from .base import Col, Dataset, Filter, register
from .helpers import bool_choices, choices_of, lp_name, property_names, ref_col, sub_count, sub_sum

PRIMARY = Q(payment_status="completed") & ~Q(payment_method__in=list(RESALE_PAYMENT_METHODS) + [PLAN_SPLIT_METHOD])
# Units SOLD FROM THE OFFERING (C5) — the platform's own rule (investments.services.sold_tokens):
# every completed purchase except resales. A partial plan sale (plan_split) carries its share of
# the original primary purchase (the original is reduced by the same), so it stays in.
SOLD = Q(payment_status="completed") & ~Q(payment_method__in=list(RESALE_PAYMENT_METHODS))
# a person counted as an investor: never a test, demo or staff account (as the investors list, P-03)
PERSON = Q(user__is_test=False, user__is_staff=False, user__is_superuser=False)


def _zero_if_none(path):
    """A wallet figure: no wallet record yet reads $0.00 (nothing is in it), never a blank."""
    return Coalesce(F(path), Value(0, output_field=DecimalField(max_digits=20, decimal_places=2)))


def offering_purchase():
    """A purchase of the offering's own units — the purchases R-11 and "units sold" count: completed, not
    a resale, gift or transfer, and not a part split off a plan someone had already taken over whole."""
    from .transactions import _resold_part

    return SOLD & ~_resold_part()
# What a purchase stood at for its buyer: frozen when they handed the whole plan over (a later holder
# selling part of it reduces the plan's own row, which is bookkeeping, not what the first buyer put in).
_HELD_VALUE = Coalesce(F("closed_value"), F("amount_invested"))


def sold_at_expr():
    """When a purchase's units were SOLD from the offering: its own date, or — for a partial plan
    sale — the date of the original primary purchase it was carved from (a split of a split is
    followed back up to four levels), so a period's units sold never move to a later month."""
    from django.db.models import Case, DateTimeField, F, OuterRef as _OR, Subquery, When
    from django.db.models.functions import Coalesce

    root = Coalesce(*[_OR(f"installment_plan{'__split_from' * n}_id") for n in (4, 3, 2, 1)])
    original = (Investment.objects.filter(installment_plan_id=root)
                .exclude(payment_method=PLAN_SPLIT_METHOD).order_by("created_at").values("created_at")[:1])
    return Case(When(payment_method=PLAN_SPLIT_METHOD,
                     then=Coalesce(Subquery(original), F("created_at"))),
                default=F("created_at"), output_field=DateTimeField())


# --------------------------------------------------------------------------- #
# What counts as "a purchase" by an investor (K-03, K-05, K-06, funnel, 360):
#   * a completed PRIMARY purchase (its Investment row; dated created_at), and
#   * a completed SECONDARY-market deal where they are the buyer (each executed deal row, incl.
#     the part of an installment plan; dated completed_at).
# Units received as a gift / family transfer / estate are NOT purchases, and the cost-basis rows a
# market purchase may also leave in Investment are not counted again (the deal is the purchase).
# --------------------------------------------------------------------------- #
def _parse_upto(v):
    """Filter value → (yes, cutoff): True / "true" / "1" = yes with no cutoff; {"to": date} = yes,
    counting only purchases up to the end of that day (a past period's position)."""
    if isinstance(v, dict):
        from .base import _parse_dt

        return True, _parse_dt(v.get("to"), end=True)
    return v in (True, "true", "1"), None


def _primary_purchases(upto=None, start=None):
    qs = Investment.objects.filter(PRIMARY, user=OuterRef("pk"))
    if upto is not None:
        qs = qs.filter(created_at__lte=upto)
    if start is not None:
        qs = qs.filter(created_at__gte=start)
    return qs


def _market_purchases(upto=None, start=None, role="buyer"):
    from apps.secondary_market.models import SecondaryMarketListing

    qs = SecondaryMarketListing.objects.filter(status="completed", **{role: OuterRef("pk")})
    if upto is not None:
        qs = qs.filter(completed_at__lte=upto)
    if start is not None:
        qs = qs.filter(completed_at__gte=start)
    return qs


def _buyer(qs, v):
    yes, upto = _parse_upto(v)
    qs = qs.annotate(_b_primary=Exists(_primary_purchases(upto)), _b_market=Exists(_market_purchases(upto)))
    cond = Q(_b_primary=True) | Q(_b_market=True)
    return qs.filter(cond) if yes else qs.exclude(cond)


def _purchase_count(upto=None):
    from apps.secondary_market.models import SecondaryMarketListing

    extra = {"created_at__lte": upto} if upto is not None else {}
    extra_m = {"completed_at__lte": upto} if upto is not None else {}
    return (sub_count(Investment, "user", q=PRIMARY, **extra)
            + sub_count(SecondaryMarketListing, "buyer", status="completed", **extra_m))


def _market_bought():
    from django.db.models import ExpressionWrapper

    from apps.secondary_market.models import SecondaryMarketListing

    value = ExpressionWrapper(F("token_amount") * F("unit_price"), output_field=DecimalField(max_digits=20, decimal_places=2))
    return sub_sum(SecondaryMarketListing, "buyer", value, status="completed")


def _first(model, user_field, date_field, **flt):
    from django.db.models import DateTimeField, Min, Subquery

    sq = (model.objects.filter(**{user_field: OuterRef("pk")}, **flt).order_by()
          .values(user_field).annotate(_m=Min(date_field)).values("_m"))
    return Subquery(sq, output_field=DateTimeField())


def _first_deposit():
    from apps.wallets.models import Deposit

    return Coalesce(_first(Deposit, "user", "credited_at", credited=True), _first(Deposit, "user", "created_at", credited=True))


def _first_purchase():
    """E12: the investor's first completed purchase — from an offering or on the secondary market."""
    from django.db.models.functions import Least

    from apps.secondary_market.models import SecondaryMarketListing

    from django.db.models import DateTimeField, Min, Subquery

    primary = Subquery(Investment.objects.filter(PRIMARY, user=OuterRef("pk")).order_by()
                       .values("user").annotate(_m=Min("created_at")).values("_m"), output_field=DateTimeField())
    market = _first(SecondaryMarketListing, "buyer", "completed_at", status="completed")
    return Least(primary, market)   # PostgreSQL LEAST skips NULLs


STAGES = {"registered": ("Registered", "مسجّل"), "verified": ("Verified", "متحقق منه"),
          "funded": ("Funded", "موّل حسابه"), "bought": ("Bought", "اشترى")}


def _stage():
    """E12: how far the investor has gone — registered → verified → funded → bought (the furthest step)."""
    from django.db.models import Case, CharField, When

    from apps.secondary_market.models import SecondaryMarketListing
    from apps.wallets.models import Deposit

    bought = (Exists(Investment.objects.filter(PRIMARY, user=OuterRef("pk")))
              | Exists(SecondaryMarketListing.objects.filter(buyer=OuterRef("pk"), status="completed")))
    funded = Exists(Deposit.objects.filter(user=OuterRef("pk"), credited=True))
    return Case(When(bought, then=Value("bought")), When(funded, then=Value("funded")),
                When(kyc__status="approved", then=Value("verified")),
                default=Value("registered"), output_field=CharField())


def _repeat(qs, v):
    yes, upto = _parse_upto(v)
    qs = qs.annotate(_n_purchases=_purchase_count(upto))
    return qs.filter(_n_purchases__gte=2) if yes else qs.filter(_n_purchases__lt=2)


def _active(qs, v):
    """§06 approved definition (K-DEF) — an active investor in a period: a verified investor holding at
    least one unit at the end of the period, or who bought or sold during it (verified either way: the
    definition is of a verified investor; each counted once)."""
    from apps.lp.models import LPMarketListing

    from .base import _parse_dt

    v = v if isinstance(v, dict) else {}
    start, end = _parse_dt(v.get("from")), _parse_dt(v.get("to"), end=True)
    traded = (Q(_a_primary=True) | Q(_a_bought=True) | Q(_a_sold=True) | Q(_a_lp_sold=True))
    lp_sold = LPMarketListing.objects.filter(status="completed", seller=OuterRef("pk"))
    if start is not None:
        lp_sold = lp_sold.filter(completed_at__gte=start)
    if end is not None:
        lp_sold = lp_sold.filter(completed_at__lte=end)
    qs = qs.annotate(_a_primary=Exists(_primary_purchases(end, start)),
                     _a_bought=Exists(_market_purchases(end, start, "buyer")),
                     _a_sold=Exists(_market_purchases(end, start, "seller")),
                     _a_lp_sold=Exists(lp_sold))
    holders = _holders_at(end)
    verified = Q(kyc__status="approved") & (Q(kyc__approved_at__lte=end) if end is not None else Q())
    return qs.filter(verified & (traded | Q(pk__in=holders)))


def holders_known(end) -> bool:
    """Whether the units held at `end` can be read: now, or a closing run of that day that holds them
    (a rebuilt month end has no holdings; a manual snapshot is a reading during the day)."""
    from django.utils import timezone as _tz

    if end is None or _tz.localtime(end).date() >= _tz.localdate():
        return True
    from apps.control.history import closing_snapshot

    return closing_snapshot(_tz.localtime(end).date(), holdings=True) is not None


def _holders_at(end):
    """Users holding ≥1 unit at `end`: today's holdings for a period running to now, else the
    holdings in the closing run of that day (P-04). With none the holders part cannot be read and
    K-05 is unavailable for that period (`holders_known`) — never the traders alone."""
    import datetime as _dt

    from django.utils import timezone as _tz

    if end is None or _tz.localtime(end).date() >= _tz.localdate():
        return (OwnershipToken.objects.filter(status="active", token_amount__gt=0)
                .values("wallet__user_id"))
    from apps.control.history import closing_snapshot
    from apps.control.models import SnapshotRow

    snap = closing_snapshot(_tz.localtime(end).date(), holdings=True)
    if snap is None:
        return User.objects.none().values("pk")
    return (SnapshotRow.objects.filter(snapshot=snap, subject="holding", user__isnull=False, quantity__gt=0)
            .values("user_id"))


def investor_queryset():
    """Investors = non-staff accounts registered as investors, plus any account (of any role)
    that has bought units — so every buyer is counted once (P-03)."""
    bought = Investment.objects.filter(user=OuterRef("pk"), payment_status="completed")
    return (User.objects.filter(is_staff=False, is_superuser=False)
            .annotate(_bought=Exists(bought), _bought_market=Exists(_market_purchases()))
            .filter(Q(profile__role="investor") | Q(_bought=True) | Q(_bought_market=True))
            .select_related("profile", "kyc", "balance", "profile__referred_by_broker"))


def _depositor(qs, yes: bool):
    """Accounts with at least one credited wallet deposit (card, crypto or bank)."""
    from apps.wallets.models import Deposit

    has = Exists(Deposit.objects.filter(user=OuterRef("pk"), credited=True))
    return qs.annotate(_deposited=has).filter(_deposited=yes)


def _funded(qs, yes: bool):
    """First money in: a credited deposit OR a completed purchase paid directly (card / crypto)."""
    from apps.wallets.models import Deposit

    dep = Exists(Deposit.objects.filter(user=OuterRef("pk"), credited=True))
    paid = Exists(Investment.objects.filter(user=OuterRef("pk"), payment_status="completed"))
    qs = qs.annotate(_dep=dep, _paid=paid)
    return qs.filter(Q(_dep=True) | Q(_paid=True)) if yes else qs.filter(_dep=False, _paid=False)


def _inactive(qs, yes: bool):
    """No sign-in and no purchase in the last 90 days."""
    import datetime as _dt

    from django.utils import timezone as _tz

    cutoff = _tz.now() - _dt.timedelta(days=90)
    recent = Exists(Investment.objects.filter(user=OuterRef("pk"), created_at__gte=cutoff))
    qs = qs.annotate(_recent=recent)
    active = Q(_recent=True) | Q(last_login__gte=cutoff)
    return qs.exclude(active) if yes else qs.filter(active)


def _country(prefix: str = ""):
    """The party's residence country: the verified (KYC) one first, else the profile's."""
    return Coalesce(NullIf(F(f"{prefix}kyc__country"), Value("")), NullIf(F(f"{prefix}profile__country"), Value("")),
                    Value(""))


def _bought_from(path):
    """The investors a developer's / owner's "unique investors" counts: a completed primary purchase
    of one of its properties."""
    def hook(qs, party_id):
        return qs.filter(Exists(Investment.objects.filter(offering_purchase(), user=OuterRef("pk"),
                                                          property__is_test=False, **{path: party_id})))
    return hook


def party_sold_hook(prop_path):
    """The purchases a developer's / owner's "units sold" and "sales" add up: completed purchases from the
    offering of its live properties (resales left out; test buyers are left out by the list itself)."""
    def hook(qs, party_id):
        return qs.filter(SOLD, property__is_test=False, user__is_test=False,
                         **{f"property__{prop_path}": party_id}).distinct()
    return hook


def party_credit_hook(profile_model):
    """The ledger entries a developer's / owner's "Credited to it" adds up: sale proceeds credited to its
    wallet (test properties left out)."""
    def hook(qs, party_id):
        user_id = profile_model.objects.filter(pk=party_id).values_list("user_id", flat=True).first()
        if user_id is None:                      # no such developer / owner: nothing, not "entries with no party"
            return qs.none()
        return qs.filter(Q(property__is_test=False) | Q(property__isnull=True),
                         party_id=user_id, book="payable", category="owner_payable")
    return hook


def _party_names(model):
    def names(pk):
        row = model.objects.filter(pk=pk).values_list("company_name", "contact_name").first()
        if not row:
            return None
        name = row[0] or row[1] or ""
        return (name, name)
    return names


def _bought_property(qs, property_id):
    """The investors a property's "unique buyers" counts: a completed primary purchase of it."""
    return qs.filter(Exists(Investment.objects.filter(offering_purchase(), user=OuterRef("pk"),
                                                      property_id=property_id)))



def _investors_of(props):
    """RPT scope by property / property country on the investor reports: the investors of those
    properties — who bought units in them (any completed purchase, primary or resale) or hold units
    of them now."""
    return (Q(pk__in=Investment.objects.filter(payment_status="completed", property__in=props).values("user_id"))
            | Q(pk__in=OwnershipToken.objects.filter(status="active", token_amount__gt=0,
                                                     property_id__in=props.values("slug")).values("wallet__user_id")))


def _invested_names(user_ref="pk", q=None):
    """The names of the properties a user bought, one entry per property. `user_ref`: the row's path to
    the user; `q`: which purchases count (default: any completed one)."""
    from django.contrib.postgres.aggregates import StringAgg

    from django.db.models.functions import Concat

    # one entry per property — "name␟slug" — read back in the reader's language by _names_ar
    bought = Investment.objects.filter(user=OuterRef(OuterRef(user_ref)), property=OuterRef("pk"))
    bought = bought.filter(q) if q is not None else bought.filter(payment_status="completed")
    mine = Exists(bought)
    return Subquery(Property.objects.filter(mine).order_by().annotate(_one=Value(1))
                    .values("_one").annotate(_n=StringAgg(Concat("name", Value(_SEP), "slug", output_field=CharField()), delimiter=" · ",
                                                          ordering=("name", "slug"))).values("_n")[:1],
                    output_field=CharField())


_SEP = "\u241f"


def _names_ar(text, lang):
    """The property names in the reader's language — each property by its own record (two properties
    with the same English name stay two, each with its own Arabic name)."""
    if not text:
        return text
    pairs = [(e.split(_SEP) + [""])[:2] for e in text.split(" · ")]
    if lang != "ar":
        return " · ".join(n for n, _s in pairs)
    ar = dict(Property.objects.filter(slug__in=[s for _n, s in pairs]).values_list("slug", "name_ar"))
    return " · ".join(ar.get(s) or n for n, s in pairs)


def _no_documents_filter(user_path, party_type):
    """C13: the party has no document KEPT at Capimax as this kind of party — a copy that failed, one
    only at Sumsub, or the same person's documents as another party type (an investor's KYC for a
    developer) do not count."""
    def apply(qs, v):
        has = Exists(ArchivedDocument.objects.filter(party_user=OuterRef(user_path), party_type=party_type,
                                                     archive_status=ArchivedDocument.ArchiveStatus.ARCHIVED))
        return qs.annotate(_has_doc=has).filter(_has_doc=not (v in (True, "true", "1")))
    return apply


KYC_CHOICES = {**choices_of(UserKYC, "status"), "not_started": ("Not started", "لم يبدأ")}


def _kyc_filter(qs, v):
    """Verification status; "not started" = no verification record at all."""
    vals = [str(x) for x in (v if isinstance(v, (list, tuple)) else [v])]
    q = Q(kyc__status__in=[x for x in vals if x != "not_started"])
    if "not_started" in vals:
        q |= Q(kyc__isnull=True) | Q(kyc__status="")
    return qs.filter(q)


@register
class Investors(Dataset):
    key, en, ar, module, entity = "investors", "Investors", "المستثمرون", "M02", "investor"
    pin_hooks = {"bought_property_id": _bought_property,
                 "bought_developer_id": _bought_from("property__developer_account_id"),
                 "bought_owner_id": _bought_from("property__owner_links__owner_id")}
    pin_labels = {"bought_property_id": ("Bought units in", "اشتروا وحدات في", lambda v: property_names(pk=v)),
                  "bought_developer_id": ("Bought from the properties of", "اشتروا من عقارات",
                                          lambda v: _party_names(DeveloperProfile)(v)),
                  "bought_owner_id": ("Bought from the properties of", "اشتروا من عقارات",
                                      lambda v: _party_names(OwnerProfile)(v))}
    property_q = staticmethod(_investors_of)
    description_en = "Every investor account: identity, verification, activity and balances."
    description_ar = "كل حسابات المستثمرين: الهوية والتحقق والنشاط والأرصدة."
    date_field = "date_joined"
    party_field = "pk"
    test_field = "is_test"
    default_sort = "-date_joined"
    search_fields = ("email", "profile__full_name", "kyc__first_name", "kyc__last_name", "profile__phone",
                     "wallet__wallet_address")
    columns = [
        ref_col("investor"),
        Col("name", "Name", "الاسم", field="profile__full_name", category="personal", link=("investor", "pk")),
        Col("email", "Email", "البريد الإلكتروني", type="email", field="email", category="personal"),
        Col("phone", "Phone", "الهاتف", field="profile__phone", category="personal", default=False),
        Col("residence", "Residence country", "دولة الإقامة", type="country", annot=_country()),
        Col("nationality", "Nationality", "الجنسية", type="country", field="kyc__nationality", category="personal"),
        Col("joined", "Registered", "تاريخ التسجيل", type="datetime", field="date_joined"),
        Col("role", "Account role", "نوع الحساب", type="status", field="profile__role",
            choices=choices_of(Profile, "role"), default=False),
        Col("account_status", "Account status", "حالة الحساب", type="status", field="is_active",
            choices=bool_choices(("Active", "نشط"), ("Inactive", "غير نشط")), default=False),
        Col("kyc", "Verification", "التحقق", type="status", choices=KYC_CHOICES,
            annot=Coalesce(NullIf(F("kyc__status"), Value("")), Value("not_started"), output_field=CharField())),
        Col("kyc_approved", "Verified on", "تاريخ التحقق", type="datetime", field="kyc__approved_at", default=False),
        Col("first_deposit", "First deposit", "أول إيداع", type="datetime", default=False, annot=_first_deposit(),
            description_en="When the first wallet deposit was credited.", description_ar="تاريخ إضافة أول إيداع للمحفظة."),
        Col("first_purchase", "First purchase", "أول شراء", type="datetime", default=False, annot=_first_purchase(),
            description_en="The first completed purchase, from an offering or on the secondary market.",
            description_ar="أول عملية شراء مكتملة، من طرح أو من السوق الثانوي."),
        Col("stage", "Stage reached", "المرحلة التي بلغها", type="status", default=False, annot=_stage(), choices=STAGES,
            description_en="The furthest step: registered → verified → funded (a deposit) → bought.",
            description_ar="أبعد خطوة: مسجّل ← متحقق منه ← موّل حسابه (إيداع) ← اشترى."),
        Col("broker", "Referring broker", "الوسيط المحيل", field="profile__referred_by_broker__contact_name",
            category="personal", link=("broker", "profile__referred_by_broker_id")),
        Col("source", "Registration source", "مصدر التسجيل", annot=Coalesce(
            NullIf(F("profile__referred_by_broker__referral_code"), Value("")), Value("direct")), default=False,
            choices={"direct": ("Direct (no referral)", "مباشر (بدون إحالة)")}),
        Col("properties", "Properties held", "العقارات المملوكة", type="int",
            annot=sub_count(OwnershipToken, "wallet__user", "property_id", status="active", token_amount__gt=0),
            description_en="Distinct properties the investor holds units in now, however acquired "
                           "(primary, secondary market, liquidity market, plan sale, gift, inheritance).",
            description_ar="عدد العقارات المختلفة التي يملك المستثمر وحدات فيها الآن، أياً كانت طريقة "
                           "الحصول عليها (طرح أولي، سوق ثانوي، سوق السيولة، بيع خطة، هدية، ميراث)."),
        Col("purchases", "Primary purchases", "عمليات الشراء الأولية", type="int",
            annot=sub_count(Investment, "user", q=PRIMARY)),
        # M02-C3: every property they put money into (any channel), whether or not they still hold it
        Col("invested_properties", "Properties invested in", "العقارات المستثمر فيها", type="int", default=False,
            annot=sub_count(Investment, "user", "property", payment_status="completed"),
            description_en="Distinct properties with a completed purchase of theirs (any channel), held now or not.",
            description_ar="العقارات المختلفة التي لهم فيها عملية شراء مكتملة (بأي طريقة)، سواء ما زالوا يملكون فيها أم لا."),
        Col("invested_property_names", "Property names", "أسماء العقارات", default=False, annot=_invested_names(),
            localize=_names_ar),
        Col("invested", "Invested in offerings (USD)", "المستثمر في الطروحات (دولار)", type="money", agg="sum",
            annot=sub_sum(Investment, "user", _HELD_VALUE, q=PRIMARY),
            description_en="Unit value of completed primary purchases (fees excluded).",
            description_ar="قيمة الوحدات في عمليات الشراء الأولية المكتملة (بدون الرسوم)."),
        # A15: what the investor paid for units bought from other investors, and the two together.
        Col("market_invested", "Bought on the market (USD)", "المشترى من السوق (دولار)", type="money", agg="sum",
            default=False, annot=_market_bought(),
            description_en="Full value of the units bought on the secondary market (units × price; for an "
                           "installment position this includes the installments taken over). Fees excluded.",
            description_ar="القيمة الكاملة للوحدات المشتراة من السوق الثانوي (الوحدات × السعر؛ ولمركز التقسيط تشمل "
                           "الأقساط المنتقلة للمشتري). بدون الرسوم."),
        Col("total_invested", "Total invested (USD)", "إجمالي الاستثمار (دولار)", type="money", agg="sum",
            default=False, annot=sub_sum(Investment, "user", _HELD_VALUE, q=PRIMARY) + _market_bought(),
            description_en="Invested in offerings + bought on the market. Per investor only: summed over "
                           "investors a resold unit counts for both its seller and its buyer.",
            description_ar="المستثمر في الطروحات + المشترى من السوق. للمستثمر الواحد فقط: عند الجمع على كل "
                           "المستثمرين تُحسب الوحدة المعاد بيعها للبائع والمشتري معاً."),
        Col("units", "Units held", "الوحدات المملوكة", type="int", agg="sum",
            annot=sub_sum(OwnershipToken, "wallet__user", "token_amount", status="active")),
        # M02-C6: returns already in the investor's wallet vs declared and not yet credited.
        Col("returns_paid", "Returns distributed (USD)", "العوائد الموزعة (دولار)", type="money", agg="sum",
            default=False, annot=sub_sum(DistributionPayout, "user", "share_amount_usd", credited=True),
            description_en="Rental returns credited to the investor's wallet.",
            description_ar="عوائد الإيجار التي أضيفت إلى محفظة المستثمر."),
        Col("returns_due", "Returns due (USD)", "العوائد المستحقة (دولار)", type="money", agg="sum",
            default=False, annot=sub_sum(DistributionPayout, "user", "share_amount_usd", credited=False),
            description_en="The investor's share of returns already declared but not yet credited to the wallet.",
            description_ar="حصة المستثمر من عوائد أُعلنت ولم تُضف إلى المحفظة بعد."),
        # no wallet record yet = nothing in it: $0.00, never a blank
        Col("balance", "Wallet available (USD)", "المتاح في المحفظة (دولار)", type="money", agg="sum",
            annot=_zero_if_none("balance__current_balance")),
        Col("reserved", "Reserved for withdrawals (USD)", "محجوز لطلبات السحب (دولار)", type="money",
            annot=_zero_if_none("balance__reserved"), default=False),
        Col("last_login", "Last sign-in", "آخر دخول", type="datetime", field="last_login", default=False),
        Col("is_test", "Test account", "حساب تجريبي", type="bool", field="is_test", default=False),
    ]
    filters = [
        Filter("kyc", "Verification", "التحقق", "multi", field="kyc__status", choices=KYC_CHOICES, apply=_kyc_filter),
        Filter("residence", "Residence country", "دولة الإقامة", "text", apply=lambda qs, v: qs.filter(
            Q(kyc__country__iexact=v) | Q(profile__country__iexact=v))),
        Filter("nationality", "Nationality", "الجنسية", "text", field="kyc__nationality"),
        Filter("broker", "Referred by broker", "عن طريق وسيط", "bool",
               apply=lambda qs, v: qs.filter(profile__referred_by_broker__isnull=not (v in (True, "true", "1")))),
        Filter("verified_on", "Verified between", "تاريخ التحقق بين", "daterange", field="kyc__approved_at"),
        Filter("depositor", "Funded the wallet", "أودع في المحفظة", "bool",
               apply=lambda qs, v: _depositor(qs, v in (True, "true", "1"))),
        Filter("inactive", "Inactive for 90 days", "غير نشط منذ 90 يوماً", "bool",
               apply=lambda qs, v: _inactive(qs, v in (True, "true", "1"))),
        Filter("no_documents", "No document archived", "لا توجد مستندات مؤرشفة", "bool",
               apply=_no_documents_filter("pk", "investor")),
        Filter("funded", "Funded (deposit or paid purchase)", "موّل حسابه (إيداع أو شراء مدفوع)", "bool",
               apply=lambda qs, v: _funded(qs, v in (True, "true", "1"))),
        Filter("buyer", "Completed a purchase", "أتم عملية شراء", "bool", apply=_buyer),
        Filter("repeat", "Bought more than once", "اشترى أكثر من مرة", "bool", apply=_repeat),
        Filter("active", "Active in the period", "نشط في الفترة", "daterange", apply=_active),
        Filter("holder", "Currently holds units", "يملك وحدات حالياً", "bool",
               apply=lambda qs, v: qs.filter(**{"wallet__ownership_tokens__status": "active",
                                                "wallet__ownership_tokens__token_amount__gt": 0}).distinct()
               if v in (True, "true", "1") else qs.exclude(wallet__ownership_tokens__status="active")),
        Filter("joined", "Registered between", "تاريخ التسجيل", "daterange", field="date_joined"),
    ]

    def base_queryset(self):
        return investor_queryset()

    def profile_base_queryset(self):
        # Any account opens as a party profile (an LP or owner who sold units, a requester…).
        return User.objects.select_related("profile", "kyc", "balance", "profile__referred_by_broker")



def _kyb_party(model, key, en, ar, module, entity, extra_cols=(), date="applied_at", extra_filters=(), related=()):
    class _DS(Dataset):
        pass
    _DS.key, _DS.en, _DS.ar, _DS.module, _DS.entity = key, en, ar, module, entity
    _DS.date_field = date
    _DS.party_field = "user"
    _DS.test_field = "user__is_test"
    _DS.default_sort = f"-{date}"
    names = {f.name for f in model._meta.fields}
    _DS.search_fields = tuple(x for x in ("company_name", "contact_name", "email", "user__email") if x in names or "__" in x)
    cols = [ref_col(entity)]
    if "company_name" in names:
        cols.append(Col("company", "Company", "الشركة", field="company_name", link=(entity, "pk")))
    if model.__name__ == "LiquidityProvider":
        # the provider as named everywhere (company, or its LPR-… reference when it has no company)
        cols.append(Col("provider", "Provider", "المزود", annot=lp_name(), link=(entity, "pk"), default=False,
                        category="personal"))
    cols += [
        Col("contact", "Contact", "جهة الاتصال", field="contact_name", category="personal",
            link=(entity, "pk") if "company_name" not in names else None),
        Col("email", "Email", "البريد الإلكتروني", type="email", field="email", category="personal"),
        Col("phone", "Phone", "الهاتف", field="phone", category="personal", default=False),
    ]
    if "country" in names:
        cols.append(Col("country", "Country", "الدولة", type="country", field="country"))
    cols += [
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(model, "status")),
    ]
    if "kyb_status" in names:
        cols.append(Col("kyb", "Business verification", "التحقق من المنشأة", type="status", field="kyb_status",
                        choices=choices_of(model, "kyb_status")))
    cols += [Col("applied", "Applied", "تاريخ الطلب", type="datetime", field=date),
             Col("approved", "Approved", "تاريخ الاعتماد", type="datetime", field="approved_at", default=False)]
    cols += list(extra_cols)
    _DS.columns = cols
    _DS.filters = [Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(model, "status"))]
    if "kyb_status" in names:
        _DS.filters.append(Filter("kyb", "Business verification", "التحقق من المنشأة", "multi", field="kyb_status",
                                  choices=choices_of(model, "kyb_status")))
    if "country" in names:
        _DS.filters.append(Filter("country", "Country", "الدولة", "text", field="country"))
    # C13: approved parties of every type with no document kept at Capimax.
    _DS.filters.append(Filter("no_documents", "No document archived", "لا توجد مستندات مؤرشفة", "bool",
                              apply=_no_documents_filter("user", entity)))
    _DS.filters += list(extra_filters)
    _DS.base_queryset = lambda self: model.objects.select_related("user", *related)
    _DS.__name__ = f"DS_{key}"
    return register(_DS)


def _money_cols(prop_path, shared=False, pin="", sold_pin="", credit_pin=""):
    """C9 / M05-C2 — a developer's / owner's picture: units offered, sold and remaining of their
    properties, the unique investors who bought them, what was sold and collected, what the platform
    credited to them (owner payable), what they withdrew and the balance they hold now — with the
    property register's own definitions (a test account's purchase is never a sale; units offered =
    sold + held by test accounts + remaining). `prop_path` = the path from a property to this party.
    `shared`: a property can have several owners, so its figures are shown for each of them and are
    not added up across owners."""
    from django.db.models import Case, When

    from apps.control.models import PlatformLedgerEntry
    from apps.installments.models import InstallmentPayment
    from apps.wallets.models import Withdrawal

    money = DecimalField(max_digits=20, decimal_places=2)
    upfront = Case(When(is_installment=True, then=Coalesce(F("down_payment_amount"), Value(0, output_field=money))),
                   default=F("amount_invested"), output_field=money)
    on_prop = f"property__{prop_path}"
    real = Q(user__is_test=False)                  # as the property register: test buyers are not sales
    live = Q(property__is_test=False)              # … and a test property is not one of its properties
    each = None if shared else "sum"               # a co-owned property counts once for each owner
    note_en = " A property owned jointly counts in full for each of its owners." if shared else ""
    note_ar = " العقار المملوك لأكثر من مالك يُحسب كاملاً لكل مالك." if shared else ""
    supply = sub_sum(Property, prop_path, "token_supply", out=IntegerField(), is_test=False)
    sold = sub_sum(Investment, on_prop, "token_amount", out=IntegerField(), q=SOLD & real & live)
    sold_all = sub_sum(Investment, on_prop, "token_amount", out=IntegerField(), q=SOLD & live)   # incl. test accounts
    test = sub_sum(Investment, on_prop, "token_amount", out=IntegerField(), q=SOLD & ~real & live)
    sold_drill = (lambda o: ("purchases", {"pin": {sold_pin: str(o.pk)}})) if sold_pin else None
    return [
        Col("supply", "Units offered", "الوحدات المطروحة", type="int", agg=each, annot=supply,
            description_en="Units offered across its properties." + note_en,
            description_ar="الوحدات المطروحة في كل عقاراته." + note_ar),
        Col("units_sold", "Units sold", "الوحدات المباعة", type="int", agg=each, annot=sold, drill=sold_drill,
            description_en="Units sold from the offering of its properties (resales and test accounts left out)."
                           + note_en,
            description_ar="الوحدات المباعة من طرح عقاراته (دون إعادة البيع وحسابات الاختبار)." + note_ar),
        # shown, as in the property register, so units offered = sold + held by test accounts + remaining
        Col("test_units", "Units held by test accounts", "وحدات لدى حسابات الاختبار", type="int", agg=each,
            annot=test,
            description_en="Units of its properties bought by the platform's test and demo accounts — not counted "
                           "as sold, so units offered = sold + held by test accounts + remaining." + note_en,
            description_ar="وحدات من عقاراته اشترتها حسابات الاختبار والعرض بالمنصة — لا تُحسب مبيعات، لذا "
                           "الوحدات المطروحة = المباعة + لدى حسابات الاختبار + المتبقية." + note_ar),
        Col("remaining", "Units remaining", "الوحدات المتبقية", type="int", agg=each, annot=supply - sold_all,
            description_en="Units offered − units sold − units held by test accounts, as in the property register."
                           + note_en,
            description_ar="الوحدات المطروحة − المباعة − وحدات حسابات الاختبار، كما في سجل العقارات." + note_ar),
        Col("investors", "Unique investors", "المستثمرون (بدون تكرار)", type="int",
            annot=sub_count(Investment, on_prop, "user", q=offering_purchase() & PERSON & live),
            drill=lambda o: ("investors", {"pin": {pin: str(o.pk)}}),
            description_en="Investors who bought from the offering of any of its properties, each counted once.",
            description_ar="المستثمرون الذين اشتروا من طرح أي من عقاراته، كل مستثمر مرة واحدة."),
        Col("sales", "Sales of its properties (USD)", "مبيعات عقاراته (دولار)", type="money", agg=each,
            annot=sub_sum(Investment, on_prop, "amount_invested", q=SOLD & real & live), drill=sold_drill,
            description_en="Units sold from the offering of its properties (resales and test accounts left out), "
                           "at their price." + note_en,
            description_ar="الوحدات المباعة من طرح عقاراته (دون إعادة البيع وحسابات الاختبار) بسعرها." + note_ar),
        Col("collected_upfront", "Collected at purchase (USD)", "المحصل عند الشراء (دولار)", type="money", agg=each,
            annot=sub_sum(Investment, on_prop, upfront, q=SOLD & real & live), default=False),   # a split part keeps its share
        Col("collected_installments", "Installments collected (USD)", "الأقساط المحصلة (دولار)", type="money",
            agg=each, annot=sub_sum(InstallmentPayment, f"plan__{on_prop}", "amount", status="paid",
                                    plan__investor__is_test=False, plan__property__is_test=False),
            default=False),
        Col("credited", "Credited to it (USD)", "المضاف لحسابه (دولار)", type="money", agg="sum",
            annot=sub_sum(PlatformLedgerEntry, "party", "amount_usd", on="user_id", book="payable",
                          category="owner_payable",
                          # what reached its wallet, as "Withdrawn" and "Wallet balance now": the platform credits
                          # the account that submitted the property, whoever its developer / owner is now
                          q=Q(property__is_test=False) | Q(property__isnull=True)),
            drill=(lambda o: ("platform_ledger", {"pin": {credit_pin: str(o.pk)}, "include_test": True}))
            if credit_pin else None,
            description_en="Sale proceeds the platform credited to its wallet (owner / developer payable). The "
                           "platform credits the account that submitted a property, so this can include a property "
                           "now linked to another party; test properties are left out.",
            description_ar="حصيلة البيع التي أضافتها المنصة إلى محفظته (مستحقات المالك / المطور). تُضاف الحصيلة "
                           "للحساب الذي قدّم العقار، فقد تشمل عقاراً مرتبطاً الآن بطرف آخر؛ ودون العقارات "
                           "التجريبية."),
        Col("paid_out", "Withdrawn (USD)", "المسحوب (دولار)", type="money", agg="sum",
            annot=sub_sum(Withdrawal, "user", "amount", on="user_id", status="completed")),
        Col("wallet_balance", "Wallet balance now (USD)", "رصيد المحفظة الآن (دولار)", type="money", agg="sum",
            annot=_zero_if_none("user__balance__current_balance")),
    ]


_kyb_party(DeveloperProfile, "developers", "Developers", "المطورون", "M05", "developer", extra_cols=[
    Col("projects", "Projects", "المشاريع", type="int", annot=sub_count(
        Project, "developer", is_test=False)),
    Col("properties", "Properties", "العقارات", type="int", annot=sub_count(
        Property, "developer_account", is_test=False)),
    *_money_cols("developer_account", pin="bought_developer_id", sold_pin="sold_of_developer",
                 credit_pin="credited_to_developer"),
])
_kyb_party(OwnerProfile, "owners", "Owners", "الملاك", "M05", "owner", extra_cols=[
    Col("properties", "Properties", "العقارات", type="int", annot=sub_count(
        PropertyOwnerLink, "owner", property__is_test=False)),
    *_money_cols("owner_links__owner", shared=True, pin="bought_owner_id", sold_pin="sold_of_owner",
                 credit_pin="credited_to_owner"),
])
# D16 — liquidity providers: what they registered vs the money they really hold and used, the
# units they hold, the fee share they earned, and where their money goes (bank masked, wallets).
LP_HOLDING_OPEN = ("held", "listed_lp", "listed_secondary")


def _lp_holds():
    from apps.lp.models import LPHolding
    return Exists(LPHolding.objects.filter(lp=OuterRef("pk"), status__in=LP_HOLDING_OPEN, token_amount__gt=0))


def _lp_active():
    """Active = approved and holding money or units now."""
    from django.db.models import BooleanField, Case, When
    return Case(When(Q(status="approved") & (Q(current_balance__gt=0) | _lp_holds()), then=Value(True)),
                default=Value(False), output_field=BooleanField())


def _lp_active_filter(qs, v):
    on = v in (True, "true", "1")
    qs = qs.annotate(_lp_open=_lp_holds())
    cond = Q(status="approved") & (Q(current_balance__gt=0) | Q(_lp_open=True))
    return qs.filter(cond) if on else qs.exclude(cond)


def _masked_bank(field):
    from apps.control.permissions import mask_value
    return lambda o: mask_value(getattr(o, field), "bank") if getattr(o, field, None) else ""


def lp_tx_test_source():
    """Provider entries produced by a deal that is test data, by that deal's own rule (an LP-market request:
    a test seller, provider or property; a secondary deal: a test seller; a distribution: a test property)."""
    from django.db.models.functions import Cast

    from apps.lp.models import LPMarketListing
    from apps.secondary_market.models import SecondaryMarketListing

    tests = Property.objects.filter(is_test=True).values("slug")
    lp = (LPMarketListing.objects.filter(Q(seller__is_test=True) | Q(lp__user__is_test=True) | Q(property_id__in=tests))
          .annotate(_s=Cast("pk", CharField())).values("_s"))
    sm = SecondaryMarketListing.objects.filter(seller__is_test=True).annotate(_s=Cast("pk", CharField())).values("_s")
    dist = DistributionPayout.distribution.field.related_model.objects.filter(property_id__in=tests).annotate(
        _s=Cast("pk", CharField())).values("_s")
    return (Q(source_type="lp.lpmarketlisting", source_id__in=lp)
            | Q(source_type="secondary_market.secondarymarketlisting", source_id__in=sm)
            | Q(source_type="distributions.distribution", source_id__in=dist))


def _lp_cols():
    from apps.lp.models import LPHolding, LPMarketListing, LPTransaction
    test_deal = (Q(seller__is_test=True) | Q(property_id__in=Property.objects.filter(is_test=True).values("slug")))
    live_holding = ~Q(property_id__in=Property.objects.filter(is_test=True).values("slug"))
    bought = {"status": "completed"}
    done = lambda o: {"pin": {"lp_id": str(o.pk)}, "filters": {"status": ["completed"]}}
    open_pos = lambda o: ("lp_positions", {"pin": {"lp_id": str(o.pk)}, "filters": {"open": True}})
    return [
        Col("registered", "Registered liquidity (USD)", "السيولة المسجلة (دولار)", type="money", field="investment_amount",
            agg="sum", description_en="The amount the provider stated when registering — a stated intention, not money "
            "received.", description_ar="المبلغ الذي ذكره المزود عند التسجيل — نية معلنة وليس أموالاً مستلمة."),
        Col("balance", "Available balance (USD)", "الرصيد المتاح (دولار)", type="money", field="current_balance", agg="sum",
            drill=lambda o: ("lp_transactions", {"pin": {"lp_id": str(o.pk)}, "filters": {"counted": True}}),
            description_en="Money in the provider's account now, free to buy units (a withdrawal not paid out yet "
                           "has already left it).",
            description_ar="الأموال في حساب المزود الآن والمتاحة لشراء الوحدات (السحب الذي لم يُصرف بعد خرج منها)."),
        Col("committed", "Committed liquidity (USD)", "السيولة الملتزم بها (دولار)", type="money", agg="sum",
            annot=sub_sum(LPHolding, "lp", "purchase_price", q=live_holding, status__in=LP_HOLDING_OPEN),
            drill=open_pos,
            description_en="Cash the provider paid for the units it still holds. For part of an installment plan, the "
                           "installments it took over are paid through that plan and are not counted here.",
            description_ar="النقد الذي دفعه المزود مقابل الوحدات التي ما زال يملكها. لجزء من خطة تقسيط، تُدفع الأقساط "
                           "التي تحملها عبر تلك الخطة ولا تُحتسب هنا."),
        Col("used", "Paid for units (USD)", "المدفوع مقابل الوحدات (دولار)", type="money", agg="sum",
            annot=sub_sum(LPMarketListing, "lp", "total_value", q=~test_deal, **bought),
            drill=lambda o: ("lp_deals", done(o))),
        Col("deals", "Units bought (deals)", "صفقات الشراء", type="int", agg="sum",
            annot=sub_count(LPMarketListing, "lp", q=~test_deal, **bought),
            drill=lambda o: ("lp_deals", done(o))),
        Col("units", "Units held now", "الوحدات المملوكة الآن", type="int", agg="sum",
            annot=sub_sum(LPHolding, "lp", "token_amount", out=IntegerField(), q=live_holding,
                          status__in=LP_HOLDING_OPEN), drill=open_pos),
        Col("positions_value", "Positions value now (USD)", "قيمة المراكز الآن (دولار)", type="money", agg="sum",
            annot=_lp_open_value(), drill=open_pos,
            description_en="The units held now at today's unit price.",
            description_ar="الوحدات المملوكة الآن بسعر الوحدة اليوم."),
        Col("fee_share", "Fee share earned (USD)", "حصة الرسوم المكتسبة (دولار)", type="money", agg="sum",
            annot=sub_sum(LPTransaction, "lp", "amount", q=~lp_tx_test_source(), tx_type="fee_share",
                          status="completed"),
            drill=lambda o: ("lp_transactions", {"pin": {"lp_id": str(o.pk)},
                                                 "filters": {"type": ["fee_share"], "status": ["completed"]}}),
            description_en="The provider's share of deal fees, on the liquidity market and on the secondary market.",
            description_ar="حصة المزود من رسوم الصفقات في سوق السيولة والسوق الثانوي."),
        Col("active", "Active", "نشط", type="bool", annot=_lp_active(),
            description_en="Approved and holding money or units now.",
            description_ar="معتمد ولديه رصيد أو وحدات الآن."),
        Col("deposited", "Total deposited (USD)", "إجمالي الإيداعات (دولار)", type="money", field="total_deposited",
            agg="sum", default=False),
        Col("withdrawn", "Total withdrawn (USD)", "إجمالي السحوبات (دولار)", type="money", field="total_withdrawn",
            agg="sum", default=False),
        Col("earnings", "Earnings (USD)", "الأرباح (دولار)", type="money", field="total_earnings", agg="sum",
            default=False),
        # C1: the provider's business data
        Col("business_type", "Business type", "نوع النشاط", field="business_type", default=False),
        Col("registration_no", "Registration no.", "رقم السجل", field="business_registration_number",
            category="personal", default=False),
        Col("tax_id", "Tax ID", "الرقم الضريبي", field="tax_id", category="personal", default=False),
        Col("business_address", "Business address", "عنوان المنشأة", field="business_address", category="personal",
            default=False),
        Col("source_of_funds", "Source of funds", "مصدر الأموال", field="source_of_funds", default=False),
        # C1: the bank account its money is paid to (masked) and its wallets
        Col("bank", "Bank", "البنك", field="bank_name", category="bank", default=False),
        Col("bank_holder", "Account holder", "صاحب الحساب", field="bank_account_holder", category="bank", default=False),
        Col("bank_iban", "IBAN", "IBAN", value=_masked_bank("bank_iban"), category="bank", default=False),
        Col("bank_number", "Account no.", "رقم الحساب", value=_masked_bank("bank_account_number"), category="bank",
            default=False),
        Col("bank_swift", "SWIFT", "SWIFT", field="bank_swift", category="bank", default=False),
        Col("bank_country", "Bank country", "دولة البنك", field="bank_country", category="bank", default=False),
        Col("bank_currency", "Account currency", "عملة الحساب", field="bank_currency", category="bank", default=False),
        Col("bank_routing", "Routing code", "رمز التوجيه", field="bank_routing_code", category="bank", default=False),
        Col("bank_address", "Bank address", "عنوان البنك", field="bank_address", category="bank", default=False),
        Col("bank_intermediary", "Intermediary SWIFT", "SWIFT الوسيط", field="bank_intermediary_swift", category="bank",
            default=False),
        Col("beneficiary_address", "Beneficiary address", "عنوان المستفيد", field="beneficiary_address",
            category="bank", default=False),
        Col("crypto_wallet", "Payout crypto wallet", "محفظة الكريبتو للسحب", type="hash", field="crypto_wallet_address",
            default=False),
        Col("crypto_network", "Crypto network", "شبكة الكريبتو", field="crypto_network", default=False),
        Col("custody_wallet", "Platform wallet", "محفظة المنصة", type="hash", field="user__wallet__wallet_address",
            default=False),
    ]


def _lp_open_value():
    """The units a provider holds now at today's unit price (a test property left out)."""
    from django.db.models import Sum

    from apps.lp.models import LPHolding

    money = DecimalField(max_digits=20, decimal_places=2)
    price = Subquery(Property.objects.filter(slug=OuterRef("property_id")).values("token_price")[:1])
    qs = (LPHolding.objects.filter(lp=OuterRef("pk"), status__in=LP_HOLDING_OPEN)
          .exclude(property_id__in=Property.objects.filter(is_test=True).values("slug")).order_by()
          .annotate(_v=Coalesce(ExpressionWrapper(F("token_amount") * price, output_field=money), F("current_value")))
          .values("lp").annotate(_s=Sum("_v")).values("_s"))
    return Coalesce(Subquery(qs, output_field=money), Value(0, output_field=money))


_kyb_party(LiquidityProvider, "lps", "Liquidity providers", "مزودو السيولة", "M08", "lp",
           extra_cols=_lp_cols(), related=("user__wallet",), extra_filters=[
               Filter("active", "Active (approved, holding money or units)", "نشط (معتمد ولديه رصيد أو وحدات)", "bool",
                      apply=_lp_active_filter),
               Filter("holds_units", "Holds units now", "يملك وحدات الآن", "bool",
                      apply=lambda qs, v: qs.annotate(_lp_open=_lp_holds()).filter(_lp_open=v in (True, "true", "1"))),
           ])
_kyb_party(PartnerProfile, "partners", "Partners", "الشركاء", "M05", "partner")


@register
class Brokers(Dataset):
    key, en, ar, module, entity = "brokers", "Brokers", "الوسطاء", "M06", "broker"
    date_field = "applied_at"
    party_field = "user"
    test_field = "user__is_test"
    default_sort = "-applied_at"
    search_fields = ("contact_name", "email", "referral_code", "license_number")
    columns = [
        ref_col("broker"),
        Col("name", "Broker", "الوسيط", field="contact_name", category="personal", link=("broker", "pk")),
        Col("email", "Email", "البريد الإلكتروني", type="email", field="email", category="personal"),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(BrokerProfile, "status")),
        # G-05: brokers counted by country, as investors and liquidity providers are
        Col("residence", "Residence country", "دولة الإقامة", type="country", annot=_country("user__")),
        Col("code", "Referral code", "كود الإحالة", field="referral_code"),
        Col("rate", "Commission rate %", "نسبة العمولة %", type="percent", field="commission_rate"),
        Col("license", "Licence no.", "رقم الترخيص", field="license_number", default=False),
        Col("license_expiry", "Licence expiry", "انتهاء الترخيص", type="date", field="license_expiry", default=False),
        # M06-C1: the broker's referrals, split between the investors and the properties they brought
        Col("referrals", "Referred investors", "المستثمرون المحالون", type="int", agg="sum",
            annot=sub_count(Profile, "referred_by_broker", q=Q(user__is_test=False)),
            drill=lambda b: ("referrals", {"filters": {"broker": str(b.pk)}}),
            description_en="Investors who registered through the broker's code or link (test accounts left out).",
            description_ar="المستثمرون الذين سجلوا عبر كود الوسيط أو رابطه (دون حسابات الاختبار)."),
        Col("referred_properties", "Referred properties", "العقارات المحالة", type="int", agg="sum",
            annot=sub_count(BrokerLead, "broker", kind="property"),
            drill=lambda b: ("broker_leads", {"filters": {"broker": str(b.pk), "kind": ["property"]}}),
            description_en="Properties the broker brought to the platform, whatever their status.",
            description_ar="العقارات التي قدّمها الوسيط للمنصة، أياً كانت حالتها."),
        Col("commissions", "Commissions (USD)", "العمولات (دولار)", type="money", agg="sum",
            annot=sub_sum(BrokerCommission, "broker", "commission"),
            drill=lambda b: ("commissions", {"filters": {"broker": str(b.pk)}})),
        # money that has left: commissions paid, and any part the broker already withdrew before approval
        Col("paid", "Paid out (USD)", "المصروف (دولار)", type="money", agg="sum",
            annot=sub_sum(BrokerCommission, "broker", "paid_amount"),
            drill=lambda b: ("commissions", {"filters": {"broker": str(b.pk), "paid_out": True}}),
            description_en="Commission money that has left the broker's wallet: commissions paid, and any part "
                           "withdrawn before approval.",
            description_ar="ما خرج من محفظة الوسيط من العمولات: العمولات المصروفة، وأي جزء سُحب قبل الاعتماد."),
        # M06-C4: what is not paid yet, at each stage
        Col("accrued_open", "Accrued, not approved (USD)", "مستحقة غير معتمدة (دولار)", type="money", agg="sum",
            default=False,
            annot=ExpressionWrapper(sub_sum(BrokerCommission, "broker", "commission", status="accrued")
                                    - sub_sum(BrokerCommission, "broker", "paid_amount", status="accrued"),
                                    output_field=DecimalField(max_digits=20, decimal_places=2)),
            drill=lambda b: ("commissions", {"filters": {"broker": str(b.pk), "status": ["accrued"]}})),
        Col("approved_open", "Approved, not paid (USD)", "معتمدة غير مصروفة (دولار)", type="money", agg="sum",
            default=False,
            annot=ExpressionWrapper(sub_sum(BrokerCommission, "broker", "commission", status="approved")
                                    - sub_sum(BrokerCommission, "broker", "paid_amount", status="approved"),
                                    output_field=DecimalField(max_digits=20, decimal_places=2)),
            drill=lambda b: ("commissions", {"filters": {"broker": str(b.pk), "status": ["approved"]}})),
        Col("commission_remaining", "Not paid yet (USD)", "لم يُصرف بعد (دولار)", type="money", agg="sum",
            annot=ExpressionWrapper(sub_sum(BrokerCommission, "broker", "commission")
                                    - sub_sum(BrokerCommission, "broker", "paid_amount"),
                                    output_field=DecimalField(max_digits=20, decimal_places=2)),
            drill=lambda b: ("commissions", {"filters": {"broker": str(b.pk), "status": ["accrued", "approved"]}}),
            description_en="Commissions accrued or approved and not yet paid out.",
            description_ar="العمولات المستحقة أو المعتمدة التي لم تُصرف بعد."),
        Col("applied", "Applied", "تاريخ الطلب", type="datetime", field="applied_at"),
    ]
    filters = [Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(BrokerProfile, "status")),
               Filter("residence", "Residence country", "دولة الإقامة", "text", apply=lambda qs, v: qs.filter(
                   Q(user__kyc__country__iexact=v) | Q(user__profile__country__iexact=v))),
               Filter("no_documents", "No document archived", "لا توجد مستندات مؤرشفة", "bool",
                      apply=_no_documents_filter("user", "broker"))]

    def base_queryset(self):
        return BrokerProfile.objects.select_related("user")
