"""Dictionary text for the datasets in datasets/markets.py (M14-C1)."""
from __future__ import annotations


def _ref(what_en: str, what_ar: str, prefix: str) -> tuple[str, str, str, str]:
    """A record's own permanent reference (PREFIX- and the first 12 characters of its identifier)."""
    return (
        f"Permanent reference of the {what_en}, the same on every screen, report and export.",
        f"المرجع الدائم {what_ar}، وهو نفسه في كل شاشة وتقرير وملف تصدير.",
        f"{prefix}- followed by the first 12 characters of the record's internal identifier, in capitals.",
        f"{prefix}- متبوعاً بأول 12 خانة من المعرّف الداخلي للسجل.",
    )


def _linked(what_en: str, what_ar: str, prefix: str) -> tuple[str, str]:
    """How the reference of a linked record is written (calculation text)."""
    return (
        f"The {what_en}'s reference: {prefix}- followed by the first 12 characters of its internal identifier.",
        f"مرجع {what_ar}: {prefix}- متبوعاً بأول 12 خانة من المعرّف الداخلي للسجل.",
    )


_LP_NAME = (
    "The provider's company name, or its reference (LPR- followed by the first 12 characters of its "
    "identifier) when it has no company name.",
    "اسم شركة المزود، أو مرجعه (LPR- متبوعاً بأول 12 خانة من معرّفه) إذا لم يكن له اسم شركة.",
)

# what a purchase "from the offering" leaves out
_NOT_OFFERING = (
    "leaving out resales, gifts, transfers and parts of plans already taken over whole",
    "دون إعادة البيع والهدايا والتحويلات وأجزاء الخطط التي سبق نقلها كاملة",
)


DATASETS = {
    "secondary_deals": (
        "One row per offer on the secondary market, where an investor or a liquidity provider sells units, a "
        "whole installment plan or part of one to another investor; each completed sale of part of a plan has "
        "its own row.",
        "صف لكل عرض في السوق الثانوي يبيع فيه مستثمر أو مزود سيولة وحدات أو خطة تقسيط كاملة أو جزءاً منها "
        "لمستثمر آخر؛ ولكل بيع مكتمل لجزء من خطة صف مستقل.",
    ),
    "lp_deals": (
        "One row per request to sell units to the liquidity providers on the liquidity market, from an investor "
        "or a provider reselling, with its price, the seller's fee and whether a provider bought it.",
        "صف لكل طلب بيع وحدات لمزودي السيولة في سوق السيولة، من مستثمر أو من مزود يعيد البيع، مع سعره ورسوم "
        "البائع وما إذا اشتراه مزود.",
    ),
    "lp_transactions": (
        "One row per entry in a liquidity provider's account: top-ups, withdrawals, units bought on the "
        "liquidity market, sales, profits and rental returns, and its share of deal fees, in US dollars.",
        "صف لكل قيد في حساب مزود السيولة: الإيداعات وعمليات السحب والوحدات المشتراة من سوق السيولة والمبيعات "
        "والأرباح وعوائد الإيجار وحصته من رسوم الصفقات، بالدولار الأمريكي.",
    ),
    "lp_positions": (
        "One row per block of units a liquidity provider bought on the liquidity market, open or sold; when part "
        "of a block is sold, the sold units get their own row.",
        "صف لكل مجموعة وحدات اشتراها مزود السيولة من سوق السيولة، مفتوحة أو مباعة؛ وعند بيع جزء منها تُسجَّل "
        "الوحدات المباعة في صف مستقل.",
    ),
    "distributions": (
        "One row per distribution staff declared for a property and period: an amount in US dollars split among "
        "the holders of its paid-up units and credited to them when declared.",
        "صف لكل توزيع أقره الموظفون لعقار وفترة: مبلغ بالدولار الأمريكي يُقسَّم على مالكي وحداته المسددة "
        "ويُضاف إلى أرصدتهم عند إقراره.",
    ),
    "distribution_payouts": (
        "One row per investor's share of a distribution: the paid-up units counted at declaration, their share "
        "of all the units counted and the amount credited.",
        "صف لحصة كل مستثمر من توزيع: الوحدات المسددة المحتسبة وقت الإقرار ونسبتها من مجموع الوحدات المحتسبة "
        "والمبلغ المضاف.",
    ),
    "transfers": (
        "One row per gift, family transfer or inheritance transfer of property units or a wallet amount from one "
        "account to a recipient's email, from creation to delivery or return to the sender.",
        "صف لكل هدية أو تحويل عائلي أو تحويل ميراث لوحدات عقار أو مبلغ من المحفظة من حساب إلى بريد مستلم، من "
        "إنشائه حتى تسليمه أو إعادته إلى المرسل.",
    ),
    "estate_claims": (
        "One row per claim on a deceased holder's estate, filed by one of the holder's beneficiaries with a death "
        "certificate and decided by staff; approval splits the units and wallet among the beneficiaries.",
        "صف لكل مطالبة بتركة حائز متوفى يقدمها أحد المستفيدين الذين سمّاهم مع شهادة الوفاة ويبت فيها "
        "الموظفون؛ والاعتماد يوزع وحداته ورصيد محفظته على المستفيدين.",
    ),
    "beneficiaries": (
        "One row per person in an investor's beneficiary register: who they are, what they are designated as, "
        "their share, coverage and transfer condition, and their own certificate number.",
        "صف لكل شخص في سجل مستفيدي المستثمر: من هو، وصفته، ونصيبه، وما يشمله، وشرط النقل، ورقم شهادته الخاصة.",
    ),
    "family_accounts": (
        "One row per family member an investor added: a record with a name and email, not a login, that can "
        "receive family transfers and a set share of the investor's distributions.",
        "صف لكل فرد من العائلة أضافه المستثمر: سجل باسم وبريد إلكتروني وليس حساب دخول، يمكن أن يتلقى تحويلات "
        "عائلية ونسبة محددة من توزيعات المستثمر.",
    ),
    "certificates": (
        "One row per ownership certificate, issued for a completed purchase or for units received by transfer: "
        "provisional until the purchase is fully settled, then final, unless revoked by staff.",
        "صف لكل شهادة ملكية تصدر لعملية شراء مكتملة أو لوحدات وصلت بتحويل: مؤقتة حتى تكتمل تسوية الشراء ثم "
        "نهائية، ما لم يلغها الموظفون.",
    ),
    "pending_certificates": (
        "One row per completed purchase, not refunded, that has no ownership certificate, oldest first.",
        "صف لكل عملية شراء مكتملة غير مستردة لم تصدر لها شهادة ملكية، والأقدم أولاً.",
    ),
    "commissions": (
        "One row per commission a broker earned on a payment by an investor they referred (the purchase price or "
        "down payment, or an installment), credited to the broker's wallet when earned, then approved and paid.",
        "صف لكل عمولة استحقها الوسيط على دفعة من مستثمر أحاله (ثمن الشراء أو الدفعة المقدمة أو قسط)، تُضاف إلى "
        "محفظة الوسيط عند استحقاقها ثم تُعتمد وتُصرف.",
    ),
    "referrals": (
        "One row per investor who registered through a broker's referral link, with their identity check status "
        "and the purchases from the offering they made since.",
        "صف لكل مستثمر سجّل عبر رابط إحالة وسيط، مع حالة التحقق من هويته ومشترياته من الطرح منذ ذلك الحين.",
    ),
    "broker_leads": (
        "One row per referral a broker entered by hand: a client invited by email, or a property brought with its "
        "owner's details, followed from invitation or review to its outcome.",
        "صف لكل إحالة أدخلها الوسيط يدوياً: عميل دُعي بالبريد الإلكتروني، أو عقار قدّمه مع بيانات مالكه، منذ "
        "الدعوة أو المراجعة حتى نتيجتها.",
    ),
    "tickets": (
        "One row per support request an account holder opened, with its category, priority, the staff member "
        "who owns it, first reply and close times, and the record it is linked to.",
        "صف لكل طلب دعم فتحه صاحب حساب، مع تصنيفه وأولويته والموظف المسؤول عنه ووقت أول رد ووقت الإغلاق "
        "والسجل المرتبط به.",
    ),
}


FIELDS = {
    # ---- Secondary market offers & deals ------------------------------------------------------ #
    "secondary_deals.ref": _ref("offer", "للعرض", "SMD"),
    "secondary_deals.listed": (
        "When the seller put the units on offer; a completed sale of part of a plan keeps the time of the offer "
        "it came from.",
        "وقت عرض البائع للوحدات في السوق؛ ويحتفظ البيع المكتمل لجزء من خطة بوقت العرض الذي جاء منه.",
    ),
    "secondary_deals.seller": (
        "Email of the account selling: an investor, or a liquidity provider reselling units it bought on the "
        "liquidity market.",
        "البريد الإلكتروني للحساب البائع: مستثمر، أو مزود سيولة يعيد بيع وحدات اشتراها من سوق السيولة.",
    ),
    "secondary_deals.buyer": (
        "Email of the account that bought; blank while the offer is open or when it closed without a sale.",
        "البريد الإلكتروني للحساب المشتري؛ فارغ ما دام العرض مفتوحاً أو إذا أُغلق دون بيع.",
    ),
    "secondary_deals.property": (
        "Name of the property whose units are offered, as recorded when the offer was made.",
        "اسم العقار الذي تُعرض وحداته، كما سُجّل عند إنشاء العرض.",
    ),
    "secondary_deals.units": (
        "Number of units in the offer: those still offered while it is open, those sold once completed (a sold "
        "part of a plan: the units that buyer took).",
        "عدد الوحدات في العرض: المعروضة ما دام مفتوحاً، والمباعة بعد إتمامه (الجزء المباع من خطة: الوحدات التي "
        "أخذها ذلك المشتري).",
    ),
    "secondary_deals.unit_price": (
        "Price per unit set by the seller, in US dollars; for an installment plan, the price of each of the "
        "plan's units before the installments the buyer takes over are deducted.",
        "سعر الوحدة الذي حدده البائع بالدولار الأمريكي؛ ولخطة التقسيط سعر كل وحدة من وحدات الخطة قبل خصم الأقساط "
        "التي يتحملها المشتري.",
    ),
    "secondary_deals.assumed": (
        "Unpaid installments of the plan that the buyer takes over, in US dollars; 0 for fully paid units. Kept "
        "current while the offer is open.",
        "أقساط الخطة غير المسددة التي يتحملها المشتري بالدولار الأمريكي؛ صفر للوحدات المدفوعة بالكامل. وتُحدَّث "
        "ما دام العرض مفتوحاً.",
        "Units × unit price, less the cash the buyer pays for them before fees.",
        "الوحدات × سعر الوحدة، ناقص النقد الذي يدفعه المشتري مقابلها قبل الرسوم.",
    ),
    "secondary_deals.buyer_fee": (
        "Fee the buyer pays on top of the price, in US dollars; 0 on older offers where only the seller paid a "
        "fee.",
        "الرسوم التي يدفعها المشتري فوق السعر بالدولار الأمريكي؛ صفر في العروض القديمة التي كان البائع وحده يدفع "
        "فيها الرسوم.",
        "The platform fee recorded on the deal when the buyer pays it (alone, or with the seller); otherwise 0.",
        "رسوم المنصة المسجلة على الصفقة عندما يدفعها المشتري (وحده أو مع البائع)، وإلا فصفر.",
    ),
    "secondary_deals.seller_fee": (
        "Fee taken out of the seller's proceeds, in US dollars; 0 when only the buyer pays a fee.",
        "الرسوم المقتطعة من حصيلة البائع بالدولار الأمريكي؛ صفر عندما يدفع المشتري وحده الرسوم.",
        "On older offers where the seller paid, the platform fee recorded on the deal; otherwise the seller's own "
        "fee, which is not charged on units a provider resells from the liquidity market.",
        "في العروض القديمة التي كان البائع يدفع فيها: رسوم المنصة المسجلة على الصفقة؛ وإلا فرسوم البائع الخاصة، "
        "ولا تُفرض على الوحدات التي يعيد مزود السيولة بيعها من سوق السيولة.",
    ),
    "secondary_deals.fee_payer": (
        "Who carries the fee on this deal: the buyer (on top of the price), the seller (older offers, out of the "
        "price), or both, each paying their own fee under the current schedule.",
        "من يتحمل الرسوم في هذه الصفقة: المشتري (فوق السعر)، أو البائع (العروض القديمة، من السعر)، أو الطرفان "
        "وكل منهما يدفع رسومه وفق جدول الرسوم الحالي.",
    ),
    "secondary_deals.lp_share": (
        "Part of the buyer's fee paid to a liquidity provider reselling units it bought on the liquidity market, "
        "added to its provider balance at settlement, in US dollars; 0 otherwise.",
        "الجزء من رسوم المشتري الذي يُدفع لمزود سيولة يعيد بيع وحدات اشتراها من سوق السيولة، ويُضاف إلى رصيده "
        "كمزود عند التسوية، بالدولار الأمريكي؛ وصفر في غير ذلك.",
    ),
    "secondary_deals.seller_net": (
        "What the seller receives, in US dollars: the cash for the units less the seller's fee (all of the cash "
        "when only the buyer pays a fee).",
        "ما يتسلمه البائع بالدولار الأمريكي: النقد مقابل الوحدات ناقص رسوم البائع (النقد كاملاً عندما يدفع "
        "المشتري وحده الرسوم).",
    ),
    "secondary_deals.plan_part": (
        "Yes for an offer of part of an installment plan, where each buyer takes any number of its units, and for "
        "each completed sale of such a part; No otherwise.",
        "نعم لعرض جزء من خطة تقسيط يأخذ فيه كل مشترٍ ما يشاء من وحداتها، ولكل بيع مكتمل لهذا الجزء؛ ولا في غير "
        "ذلك.",
    ),
    "secondary_deals.plan_ref": (
        "Installment plan being sold, which opens its record; blank for fully paid units.",
        "خطة التقسيط المبيعة، ويفتح سجلها؛ فارغ للوحدات المدفوعة بالكامل.",
        *_linked("plan", "الخطة", "PLN"),
    ),
    "secondary_deals.plan": (
        "Installment position when the offer sells an installment plan, whole or in part, whose installments the "
        "buyer continues; Fully paid when it sells ordinary units.",
        "«مركز تقسيط» عندما يبيع العرض خطة تقسيط كاملة أو جزءاً منها يواصل المشتري أقساطها؛ و«مدفوعة بالكامل» "
        "عندما يبيع وحدات عادية.",
        "Installment position when the offer is linked to an installment plan, otherwise Fully paid.",
        "«مركز تقسيط» إذا كان العرض مرتبطاً بخطة تقسيط، وإلا «مدفوعة بالكامل».",
    ),
    "secondary_deals.status": (
        "Listed while open; Completed once sold; Cancelled when the seller withdrew it or its installment plan was "
        "paid off. Pending and Expired exist as values but the platform does not set them.",
        "«معروض» ما دام مفتوحاً، و«مكتمل» بعد البيع، و«ملغي» إذا سحبه البائع أو سُدّدت خطة التقسيط بالكامل. "
        "والقيمتان «قيد الانتظار» و«منتهي» موجودتان لكن المنصة لا تضعهما.",
    ),
    "secondary_deals.completed": (
        "When the sale settled and the units moved to the buyer; blank until sold.",
        "وقت تسوية البيع وانتقال الوحدات إلى المشتري؛ فارغ حتى البيع.",
    ),
    "secondary_deals.time_to_deal": (
        "Hours the offer waited before it was sold; blank until it is sold.",
        "عدد الساعات التي انتظرها العرض قبل بيعه؛ فارغ حتى البيع.",
        "Time from the listing to the execution, in hours rounded to one decimal.",
        "المدة من العرض حتى التنفيذ بالساعات، مقربة إلى منزلة عشرية واحدة.",
    ),
    "secondary_deals.tx": (
        "Blockchain transaction that moved the units to the buyer, or offchain: followed by the deal's identifier "
        "when the property had no deployed contract; blank until settled.",
        "معاملة البلوكشين التي نقلت الوحدات إلى المشتري، أو offchain: متبوعاً بمعرّف الصفقة إذا لم يكن للعقار عقد "
        "منشور على البلوكشين؛ فارغ حتى التسوية.",
    ),

    # ---- Liquidity market requests ------------------------------------------------------------ #
    "lp_deals.ref": _ref("request", "للطلب", "LPM"),
    "lp_deals.listed": (
        "When the seller submitted the request to the liquidity market.",
        "وقت تقديم البائع للطلب إلى سوق السيولة.",
    ),
    "lp_deals.seller": (
        "Email of the account selling: an investor, or a liquidity provider reselling to another provider.",
        "البريد الإلكتروني للحساب البائع: مستثمر، أو مزود سيولة يبيع لمزود آخر.",
    ),
    "lp_deals.lp": (
        "Liquidity provider that bought the units; blank until one buys.",
        "مزود السيولة الذي اشترى الوحدات؛ فارغ حتى يشتريها أحد المزودين.",
        *_LP_NAME,
    ),
    "lp_deals.property": (
        "Name of the property whose units are offered, as recorded with the request.",
        "اسم العقار الذي تُعرض وحداته، كما سُجّل مع الطلب.",
    ),
    "lp_deals.units": (
        "Number of units the seller asks a provider to buy.",
        "عدد الوحدات التي يطلب البائع من مزود السيولة شراءها.",
    ),
    "lp_deals.unit_price": (
        "Price per unit a provider pays, in US dollars: the unit price when the request was made, less the exit "
        "discount, on platform-priced requests, or the seller's own price on older requests.",
        "سعر الوحدة الذي يدفعه المزود بالدولار الأمريكي: سعر الوحدة وقت تقديم الطلب ناقص خصم الخروج في الطلبات "
        "التي تسعّرها المنصة، أو سعر البائع نفسه في الطلبات القديمة.",
    ),
    "lp_deals.assumed": (
        "For part of an installment plan, the unpaid installments the provider takes over with the units, in US "
        "dollars, kept current while the request is open; blank for fully paid units.",
        "لجزء من خطة تقسيط: الأقساط غير المسددة التي يتحملها المزود مع الوحدات بالدولار الأمريكي، وتُحدَّث ما دام "
        "الطلب مفتوحاً؛ فارغ للوحدات المدفوعة بالكامل.",
    ),
    "lp_deals.fee": (
        "Liquidity fee charged to the seller, in US dollars: a percentage of the cash for the units, set in the "
        "platform's settings, deducted from what the seller receives.",
        "رسوم السيولة المفروضة على البائع بالدولار الأمريكي: نسبة من النقد مقابل الوحدات تحددها إعدادات المنصة، "
        "وتُخصم مما يتسلمه البائع.",
    ),
    "lp_deals.platform_fee": (
        "Part of the seller's fee the platform keeps, in US dollars.",
        "الجزء من رسوم البائع الذي تحتفظ به المنصة بالدولار الأمريكي.",
        "Seller fee less the share paid to the provider that bought (none on older requests).",
        "رسوم البائع ناقص الحصة المدفوعة للمزود المشتري (لا حصة في الطلبات القديمة).",
    ),
    "lp_deals.net": (
        "What the seller receives, in US dollars: the cash for the units less the seller's fee.",
        "ما يتسلمه البائع بالدولار الأمريكي: النقد مقابل الوحدات ناقص رسوم البائع.",
    ),
    "lp_deals.pricing": (
        "Platform-priced: quoted at the unit price when the request was made, less the exit discount, and valid "
        "for a limited time. Seller-priced (legacy): an older request at the seller's own price, with no time limit.",
        "تسعير المنصة: يُسعَّر بسعر الوحدة وقت تقديم الطلب ناقص خصم الخروج ويصلح لمدة محدودة. تسعير البائع "
        "(قديم): طلب قديم بسعر البائع نفسه دون مهلة.",
    ),
    "lp_deals.status": (
        "Listed while waiting for a provider; Completed once one bought it; Cancelled by the seller or when its "
        "plan was paid off; Expired when the quote lapsed or the unit price changed. Pending is not used.",
        "«معروض» ما دام بانتظار مزود، و«مكتمل» بعد شراء مزود له، و«ملغي» إذا ألغاه البائع أو سُدّدت خطته، "
        "و«منتهي» إذا انقضت صلاحية التسعير أو تغيّر سعر الوحدة. ولا تُستخدم «قيد الانتظار».",
    ),
    "lp_deals.expires": (
        "Time after which a platform-priced quote can no longer be bought and the request closes as expired; "
        "blank for older seller-priced requests.",
        "الوقت الذي لا يمكن بعده شراء الطلب المسعّر من المنصة فيُغلق كمنتهٍ؛ فارغ لطلبات تسعير البائع القديمة.",
    ),
    "lp_deals.completed": (
        "When a provider bought the units and the sale settled; blank until bought.",
        "وقت شراء المزود للوحدات وتسوية البيع؛ فارغ حتى الشراء.",
    ),
    "lp_deals.tx": (
        "Blockchain transaction that moved the units to the provider; blank until bought (a sale on this market "
        "always moves the units on the blockchain).",
        "معاملة البلوكشين التي نقلت الوحدات إلى المزود؛ فارغ حتى الشراء (البيع في هذا السوق ينقل الوحدات دائماً "
        "على البلوكشين).",
    ),

    # ---- Liquidity provider account entries --------------------------------------------------- #
    "lp_transactions.ref": _ref("entry", "للقيد", "LPT"),
    "lp_transactions.date": (
        "When the entry was recorded; for a withdrawal, when the provider requested it.",
        "وقت تسجيل القيد؛ وللسحب وقت طلب المزود له.",
    ),
    "lp_transactions.lp": (
        "Liquidity provider whose account the entry was recorded in.",
        "مزود السيولة صاحب الحساب الذي سُجّل فيه القيد.",
        *_LP_NAME,
    ),
    "lp_transactions.type": (
        "Deposit (wallet top-up), Withdrawal, Purchase (units bought on the liquidity market), Sale (what sold "
        "units bring back, up to their cost), Earnings (profit over cost, or rental return) or Fee share (from a "
        "deal's fees).",
        "إيداع (شحن المحفظة)، أو سحب، أو شراء (وحدات من سوق السيولة)، أو بيع (ما تعيده الوحدات المباعة حتى حد "
        "تكلفتها)، أو أرباح (الربح فوق التكلفة أو عائد الإيجار)، أو حصة الرسوم (من رسوم صفقة).",
    ),
    "lp_transactions.direction": (
        "Whether the entry took money out of the provider's balance or added to it.",
        "هل أخرج القيد مالاً من رصيد المزود أم أضاف إليه.",
        "Money out for withdrawals and purchases; money in for every other type.",
        "«صادر» للسحب والشراء، و«وارد» لكل الأنواع الأخرى.",
    ),
    "lp_transactions.amount": (
        "Amount of the entry, always positive, in the entry's currency (US dollars for every entry the platform "
        "records); the direction says whether it went in or out.",
        "مبلغ القيد، موجب دائماً، بعملة القيد (الدولار الأمريكي في كل القيود التي تسجلها المنصة)؛ ويبين "
        "الاتجاه هل كان وارداً أم صادراً.",
    ),
    "lp_transactions.money_in": (
        "Amount added to the provider's balance, in US dollars: a completed deposit, sale, profit or fee share; 0 for money out and for an entry that is not part of the balance.",
        "المبلغ المضاف إلى رصيد المزود بالدولار الأمريكي: إيداع أو بيع أو ربح أو حصة رسوم مكتملة؛ وصفر للصادر وللقيد الذي ليس جزءاً من الرصيد.",
        "The amount of an entry that is part of the balance (completed) and is not a withdrawal or purchase; else 0.",
        "مبلغ القيد الذي هو جزء من الرصيد (مكتمل) وليس سحباً أو شراءً؛ وإلا صفر.",
    ),
    "lp_transactions.money_out": (
        "Amount taken out of the provider's balance, in US dollars: a completed purchase or withdrawal, or a withdrawal holding the money while it is paid out; 0 for money in and for a failed withdrawal, which gave the money back.",
        "المبلغ المأخوذ من رصيد المزود بالدولار الأمريكي: شراء أو سحب مكتمل، أو سحب يحجز المبلغ ريثما يُصرف؛ وصفر للوارد وللسحب الفاشل الذي أعاد المبلغ.",
        "The amount of a withdrawal or purchase that is part of the balance (completed, or a withdrawal that took the money at request and is pending or processing); else 0.",
        "مبلغ السحب أو الشراء الذي هو جزء من الرصيد (مكتمل، أو سحب أخذ المبلغ عند طلبه وهو قيد الانتظار أو التنفيذ)؛ وإلا صفر.",
    ),
    "lp_transactions.currency": (
        "Currency code of the amount; USD for every entry the platform records.",
        "رمز عملة المبلغ؛ USD في كل القيود التي تسجلها المنصة.",
    ),
    "lp_transactions.status": (
        "A withdrawal is Pending, may move to Processing, then becomes Completed once paid out, or Failed, which "
        "puts the amount back in the balance if it was taken; every other entry is recorded as Completed.",
        "السحب يكون «قيد الانتظار» وقد ينتقل إلى «قيد التنفيذ»، ثم يصبح «مكتمل» بعد صرفه، أو «فشل» فيعود المبلغ "
        "إلى الرصيد إن كان قد خُصم؛ وكل القيود الأخرى تُسجَّل «مكتمل».",
    ),
    "lp_transactions.method": (
        "How a withdrawal is paid out: bank transfer or crypto; blank for entries that are not withdrawals.",
        "طريقة صرف السحب: تحويل بنكي أو عملات رقمية؛ فارغ للقيود التي ليست سحباً.",
    ),
    "lp_transactions.destination": (
        "Account a withdrawal was sent to, masked as kept at the request: bank name and last four digits, or "
        "crypto network and shortened wallet address; blank for other entries.",
        "الحساب الذي أُرسل إليه السحب، مخفياً كما حُفظ عند الطلب: اسم البنك وآخر أربعة أرقام، أو شبكة العملة "
        "الرقمية وعنوان المحفظة مختصراً؛ فارغ للقيود الأخرى.",
    ),
    "lp_transactions.hash": (
        "Blockchain transaction of a crypto payout, when staff record one; the platform does not fill it in "
        "automatically, so it is usually blank.",
        "معاملة البلوكشين لصرف بالعملات الرقمية إذا سجّلها الموظفون؛ ولا تملؤها المنصة تلقائياً، لذا تكون فارغة "
        "عادةً.",
    ),
    "lp_transactions.processed": (
        "For a withdrawal, when it was completed or failed (blank while pending or processing); for other "
        "entries, the time they were recorded.",
        "للسحب: وقت اكتماله أو فشله (فارغ ما دام قيد الانتظار أو قيد التنفيذ)؛ وللقيود الأخرى: وقت تسجيلها.",
    ),
    "lp_transactions.notes": (
        "Text describing the entry, written by the platform (for example the sale and its units), or the "
        "provider's own note on a withdrawal request; may be blank.",
        "نص يصف القيد تكتبه المنصة (مثل البيع ووحداته)، أو ملاحظة المزود نفسه على طلب السحب؛ وقد يكون فارغاً.",
    ),

    # ---- Liquidity provider positions --------------------------------------------------------- #
    "lp_positions.lp": (
        "Liquidity provider that holds the units, or held them until they were sold.",
        "مزود السيولة الذي يملك الوحدات، أو كان يملكها حتى بيعها.",
        *_LP_NAME,
    ),
    "lp_positions.property": (
        "Name of the property the units belong to.",
        "اسم العقار الذي تتبع له الوحدات.",
    ),
    "lp_positions.units": (
        "Number of units in this position; after a partial sale, the units still held (the sold part has its own "
        "row).",
        "عدد الوحدات في هذا المركز؛ وبعد البيع الجزئي، الوحدات المتبقية (وللجزء المباع صف مستقل).",
    ),
    "lp_positions.status": (
        "Held; Listed (LP) when offered to other providers on the liquidity market; Listed (secondary) when "
        "offered on the secondary market; or Sold. Offered units go back to Held when the offer closes unsold.",
        "«محتفظ به»، أو «معروض لمزود السيولة» عند عرضه على مزودين آخرين في سوق السيولة، أو «معروض في السوق "
        "الثانوي»، أو «مباع». وتعود الوحدات المعروضة إلى «محتفظ به» إذا أُغلق العرض دون بيع.",
    ),
    "lp_positions.bought": (
        "When the provider bought the units on the liquidity market; a sold part keeps the purchase time of the "
        "position it came from.",
        "وقت شراء المزود للوحدات من سوق السيولة؛ ويحتفظ الجزء المباع بوقت شراء المركز الذي جاء منه.",
    ),
    "lp_positions.sold": (
        "When the units were sold; blank while held or offered.",
        "وقت بيع الوحدات؛ فارغ ما دامت محتفظاً بها أو معروضة.",
    ),
    "lp_positions.deal": (
        "Liquidity market request through which the provider bought these units, which opens it; blank if not "
        "linked.",
        "طلب سوق السيولة الذي اشترى المزود من خلاله هذه الوحدات، ويفتحه؛ فارغ إذا لم يكن مرتبطاً.",
        *_linked("request", "الطلب", "LPM"),
    ),

    # ---- Distributions ------------------------------------------------------------------------ #
    "distributions.ref": _ref("distribution", "للتوزيع", "DST"),
    "distributions.property": (
        "Name of the property the distribution was declared for.",
        "اسم العقار الذي أُقر له التوزيع.",
    ),
    "distributions.period": (
        "Period the distribution covers, as written by staff when declaring it (free text); may be blank.",
        "الفترة التي يغطيها التوزيع كما كتبها الموظفون عند إقراره (نص حر)؛ وقد تكون فارغة.",
    ),
    "distributions.type": (
        "How often the distribution recurs: monthly, quarterly, semi-annual, annual or special (one-off); older "
        "entries show the text staff typed; blank if not given.",
        "دورية التوزيع: شهرية أو ربع سنوية أو نصف سنوية أو سنوية أو استثنائية لمرة واحدة؛ وتظهر القيود القديمة "
        "بالنص الذي كتبه الموظفون؛ فارغ إذا لم تُحدَّد.",
    ),
    "distributions.pool": (
        "Total amount distributed, in US dollars, split among the holders of paid-up units in proportion to "
        "their units.",
        "إجمالي المبلغ الموزع بالدولار الأمريكي، مقسماً على مالكي الوحدات المسددة بنسبة وحداتهم.",
    ),
    "distributions.pay_date": (
        "Pay date given by staff (the declaration date unless another was set); the money is credited when the "
        "distribution is declared.",
        "تاريخ الصرف الذي حدده الموظفون (تاريخ الإقرار ما لم يُحدَّد غيره)؛ ويُضاف المال عند إقرار التوزيع.",
    ),
    "distributions.status": (
        "Paid once every share has been credited; Draft exists only while a declaration is being processed and "
        "is undone if it fails.",
        "«مدفوع» بعد إضافة كل الحصص؛ و«مسودة» لا توجد إلا أثناء معالجة الإقرار وتُلغى إذا فشل.",
    ),
    "distributions.declared_by": (
        "Email of the staff member who declared it (the requester when it went through an approval request); "
        "blank if not recorded.",
        "البريد الإلكتروني للموظف الذي أقر التوزيع (مقدم الطلب إذا مرّ بطلب اعتماد)؛ فارغ إذا لم يُسجَّل.",
    ),

    # ---- Distribution payouts ----------------------------------------------------------------- #
    "distribution_payouts.ref": _ref("payout", "لحصة التوزيع", "DSP"),
    "distribution_payouts.investor": (
        "Email of the investor who received this share.",
        "البريد الإلكتروني للمستثمر الذي تلقى هذه الحصة.",
    ),
    "distribution_payouts.distribution": (
        "Distribution this share belongs to, which opens it.",
        "التوزيع الذي تتبع له هذه الحصة، ويفتحه.",
        *_linked("distribution", "التوزيع", "DST"),
    ),
    "distribution_payouts.property": (
        "Name of the property the distribution was declared for.",
        "اسم العقار الذي أُقر له التوزيع.",
        "Taken from the distribution this share belongs to.",
        "مأخوذ من التوزيع الذي تتبع له الحصة.",
    ),
    "distribution_payouts.period": (
        "Period the distribution covers, as written by staff; may be blank.",
        "الفترة التي يغطيها التوزيع كما كتبها الموظفون؛ وقد تكون فارغة.",
        "Taken from the distribution this share belongs to.",
        "مأخوذ من التوزيع الذي تتبع له الحصة.",
    ),
    "distribution_payouts.units": (
        "Paid-up units the investor held when the distribution was declared; units still being paid by "
        "installments are not counted.",
        "الوحدات المسددة التي كان يملكها المستثمر وقت إقرار التوزيع؛ ولا تُحتسب الوحدات التي ما زالت تُسدَّد "
        "بالأقساط.",
    ),
    "distribution_payouts.pct": (
        "Investor's share of all the paid-up units counted in this distribution, in percent to six decimals; not "
        "a share of the property's total units.",
        "حصة المستثمر من مجموع الوحدات المسددة المحتسبة في هذا التوزيع، نسبة مئوية بست منازل عشرية؛ وليست حصة من "
        "إجمالي وحدات العقار.",
    ),
    "distribution_payouts.amount": (
        "Amount paid to this investor, in US dollars: their share rounded down to the cent, with the leftover "
        "cents going to the largest holder.",
        "المبلغ المصروف لهذا المستثمر بالدولار الأمريكي: حصته مقربة إلى الأدنى بالسنت، وتذهب السنتات المتبقية "
        "إلى أكبر مالك.",
    ),
    "distribution_payouts.credited": (
        "Yes once the share was added to the investor's wallet, or to the provider's balance for units bought on "
        "the liquidity market; part may then be set aside for family members.",
        "نعم بعد إضافة الحصة إلى محفظة المستثمر، أو إلى رصيد المزود للوحدات المشتراة من سوق السيولة؛ وقد يُجنَّب "
        "جزء منها بعد ذلك لأفراد العائلة.",
    ),
    "distribution_payouts.date": (
        "When the distribution was declared and this share calculated.",
        "وقت إقرار التوزيع واحتساب هذه الحصة.",
    ),

    # ---- Transfers & gifts -------------------------------------------------------------------- #
    "transfers.ref": (
        "Reference of the transfer, quoted alike by the sender, the recipient and staff.",
        "مرجع التحويل الذي يستخدمه المرسل والمستلم والموظفون على السواء.",
        "The transfer's own reference: TR- followed by 10 characters, the same one the sender and recipient see.",
        "مرجع التحويل الخاص به: TR- متبوعاً بعشر خانات، وهو نفسه الذي يراه المرسل والمستلم.",
    ),
    "transfers.date": (
        "When the transfer was created: by the sender, or for an inheritance when the claim was approved; any fee "
        "and wallet amount were taken from the sender's wallet then.",
        "وقت إنشاء التحويل: من المرسل، أو للميراث عند اعتماد المطالبة؛ وعندها خُصمت أي رسوم وأي مبلغ محوَّل من "
        "محفظة المرسل.",
    ),
    "transfers.kind": (
        "Gift; Family transfer (to a member of the sender's family accounts); or Inheritance (created when an "
        "inheritance claim is approved).",
        "هدية؛ أو تحويل عائلي (إلى فرد من الحسابات العائلية للمرسل)؛ أو ميراث (يُنشأ عند اعتماد مطالبة ميراث).",
    ),
    "transfers.asset": (
        "What is transferred: property units, or an amount from the sender's wallet.",
        "ما يُحوَّل: وحدات عقار، أو مبلغ من محفظة المرسل.",
    ),
    "transfers.sender": (
        "Email of the account sending; for an inheritance, the deceased holder.",
        "البريد الإلكتروني للحساب المرسل؛ وفي الميراث الحائز المتوفى.",
    ),
    "transfers.recipient": (
        "Email the transfer is addressed to; the recipient may not have an account yet.",
        "البريد الإلكتروني الموجه إليه التحويل؛ وقد لا يكون للمستلم حساب بعد.",
    ),
    "transfers.recipient_name": (
        "Recipient's name as entered by the sender, the family member's name, or the beneficiary's name for an "
        "inheritance; may be blank.",
        "اسم المستلم كما أدخله المرسل، أو اسم فرد العائلة، أو اسم المستفيد في الميراث؛ وقد يكون فارغاً.",
    ),
    "transfers.property": (
        "Name of the property whose units are transferred; blank for a wallet amount.",
        "اسم العقار الذي تُحوَّل وحداته؛ فارغ لتحويل مبلغ من المحفظة.",
    ),
    "transfers.units": (
        "Number of units transferred; 0 for a wallet amount.",
        "عدد الوحدات المحولة؛ صفر لتحويل مبلغ من المحفظة.",
    ),
    "transfers.amount": (
        "In US dollars: the amount given in a wallet transfer; for units, what they cost the sender on average "
        "(the entry price for plan units), which becomes the recipient's cost.",
        "بالدولار الأمريكي: المبلغ الممنوح في تحويل المحفظة؛ وللوحدات متوسط تكلفتها على المرسل (سعر الدخول "
        "لوحدات الخطة)، وتصبح تكلفتها على المستلم.",
    ),
    "transfers.fee": (
        "Fee charged to the sender, in US dollars: a percentage of the value set in the platform's settings for "
        "gifts and family transfers (none for inheritance); returned if the transfer does not go out.",
        "الرسوم المفروضة على المرسل بالدولار الأمريكي: نسبة من القيمة تحددها إعدادات المنصة للهدايا والتحويلات "
        "العائلية (ولا رسوم على الميراث)؛ وتُعاد إذا لم يُسلَّم التحويل.",
    ),
    "transfers.deliver_on": (
        "Date the transfer is due to go out: the day it was created, or a later date the sender chose within the "
        "allowed number of days.",
        "التاريخ المقرر لتسليم التحويل: يوم إنشائه، أو تاريخ لاحق اختاره المرسل ضمن عدد الأيام المسموح.",
    ),
    "transfers.status": (
        "Scheduled until its date; Waiting for recipient while the recipient lacks a verified email or approved "
        "identity check; Delivered; or Cancelled, Expired or Failed, each returned to the sender.",
        "«مجدول» حتى موعده، و«بانتظار المستلم» ما دام المستلم بلا بريد موثق أو تحقق هوية معتمد، و«مُسلّم»، أو "
        "«ملغى» أو «منتهي» أو «فشل» وكلها تُعاد إلى المرسل.",
    ),
    "transfers.delivered": (
        "When the units or amount reached the recipient; blank until delivered.",
        "وقت وصول الوحدات أو المبلغ إلى المستلم؛ فارغ حتى التسليم.",
    ),
    "transfers.expires": (
        "Deadline for the recipient to complete verification and receive a waiting transfer, after which it goes "
        "back to the sender; blank if it never waited, and for inheritance.",
        "آخر موعد ليُكمل المستلم التحقق ويتسلم التحويل المنتظر، وبعده يُعاد إلى المرسل؛ فارغ إذا لم ينتظر قط، "
        "وفي الميراث.",
    ),
    "transfers.closed_reason": (
        "Why the transfer went back to the sender: cancelled by the sender or by the platform, not received in "
        "time, or the reason delivery failed; blank otherwise.",
        "سبب إعادة التحويل إلى المرسل: إلغاؤه من المرسل أو من المنصة، أو عدم الاستلام في المهلة، أو سبب فشل "
        "التسليم؛ فارغ في غير ذلك.",
    ),
    "transfers.plan": (
        "Installment plan the transferred units come from; the recipient takes over their share of the remaining "
        "installments. Blank for fully paid units and wallet amounts.",
        "خطة التقسيط التي جاءت منها الوحدات المحولة؛ ويتولى المستلم حصتها من الأقساط المتبقية. فارغ للوحدات "
        "المدفوعة بالكامل ولتحويل المبالغ.",
        *_linked("plan", "الخطة", "PLN"),
    ),
    "transfers.family": (
        "Family member record the transfer was sent to; blank unless it is a family transfer.",
        "سجل فرد العائلة الذي أُرسل إليه التحويل؛ فارغ ما لم يكن تحويلاً عائلياً.",
        *_linked("family account", "الحساب العائلي", "FAM"),
    ),
    "transfers.claim": (
        "Inheritance claim whose approval created this transfer; blank unless it is an inheritance.",
        "مطالبة الميراث التي أنشأ اعتمادها هذا التحويل؛ فارغ ما لم يكن ميراثاً.",
        *_linked("claim", "المطالبة", "CLM"),
    ),
    "transfers.tx": (
        "Blockchain transaction that moved the units, or offchain: followed by the transfer's identifier when the "
        "property had no deployed contract; blank for wallet amounts and before delivery.",
        "معاملة البلوكشين التي نقلت الوحدات، أو offchain: متبوعاً بمعرّف التحويل إذا لم يكن للعقار عقد منشور على "
        "البلوكشين؛ فارغ لتحويل المبالغ وقبل التسليم.",
    ),

    # ---- Inheritance claims ------------------------------------------------------------------- #
    "estate_claims.ref": _ref("claim", "للمطالبة", "CLM"),
    "estate_claims.holder": (
        "Email of the deceased holder whose estate is claimed.",
        "البريد الإلكتروني للحائز المتوفى الذي يُطالب بتركته.",
    ),
    "estate_claims.claimant": (
        "Email of the beneficiary who filed the claim; they must be named by the holder and have a verified email "
        "and identity check.",
        "البريد الإلكتروني للمستفيد الذي قدّم المطالبة؛ ويجب أن يكون الحائز قد سمّاه وأن يكون بريده وهويته "
        "موثقين.",
    ),
    "estate_claims.certificate": (
        "The certificate number (CPB-XXXX-XXXX) the claimant quoted: their own certificate of designation, or the "
        "holder's earlier certificate for the whole list; the death certificate itself is the uploaded file.",
        "رقم الشهادة (CPB-XXXX-XXXX) الذي ذكره المطالب: شهادة التعيين الخاصة به، أو الشهادة الأقدم للحائز عن القائمة "
        "كلها؛ أما شهادة الوفاة نفسها فهي الملف المرفوع.",
    ),
    "estate_claims.date_of_death": (
        "Date of death as entered by the claimant; blank if not given.",
        "تاريخ الوفاة كما أدخله المطالب؛ فارغ إذا لم يُذكر.",
    ),
    "estate_claims.status": (
        "Submitted while under review; Approved, which splits the holder's free units and wallet among the "
        "beneficiaries and closes the holder's account; or Rejected.",
        "«مقدم» أثناء المراجعة، أو «معتمدة — وُزّعت التركة» فتُوزَّع وحدات الحائز غير المقيدة ورصيد محفظته على "
        "المستفيدين ويُغلق حسابه، أو «مرفوض».",
    ),
    "estate_claims.decided": (
        "When staff approved or rejected the claim; blank while under review.",
        "وقت اعتماد الموظفين للمطالبة أو رفضها؛ فارغ أثناء المراجعة.",
    ),
    "estate_claims.decided_by": (
        "Email of the staff member who decided (the approver when the decision went through an approval "
        "request); blank while under review.",
        "البريد الإلكتروني للموظف الذي اتخذ القرار (المعتمِد إذا مرّ القرار بطلب اعتماد)؛ فارغ أثناء المراجعة.",
    ),
    "estate_claims.decision": (
        "On approval, Fully distributed, or what was not distributed (units locked in plans or offers, or shares "
        "under 100%); on rejection, the staff note, which may be blank.",
        "عند الاعتماد: وُزّعت بالكامل، أو ما لم يُوزَّع (وحدات مقيدة في خطط أو عروض، أو نسب دون 100%)؛ وعند "
        "الرفض: ملاحظة الموظفين وقد تكون فارغة.",
    ),
    "estate_claims.notes": (
        "Notes the claimant wrote with the claim; may be blank.",
        "الملاحظات التي كتبها المطالب مع المطالبة؛ وقد تكون فارغة.",
    ),
    "estate_claims.transfers": (
        "Number of inheritance transfers the approval created, one per beneficiary for each property's units and "
        "for the wallet; 0 before approval or when rejected.",
        "عدد تحويلات الميراث التي أنشأها الاعتماد، واحد لكل مستفيد عن وحدات كل عقار وعن رصيد المحفظة؛ صفر قبل "
        "الاعتماد أو عند الرفض.",
        "Count of the transfers linked to this claim, whatever their status.",
        "عدد التحويلات المرتبطة بهذه المطالبة أياً كانت حالتها.",
    ),
    "estate_claims.date": (
        "When the claimant submitted the claim.",
        "وقت تقديم المطالب للمطالبة.",
    ),

    # ---- Beneficiaries ------------------------------------------------------------------------ #
    "beneficiaries.ref": (
        "Reference of this person in the investor's beneficiary register; it stays the same when the investor "
        "edits them.",
        "مرجع هذا الشخص في سجل مستفيدي المستثمر؛ ويبقى كما هو عندما يعدّل المستثمر بياناته.",
        "BEN- followed by the first 12 characters of the record's internal identifier, in capitals.",
        "BEN- متبوعاً بأول 12 خانة من المعرّف الداخلي للسجل.",
    ),
    "beneficiaries.holder": (
        "Email of the investor who named the beneficiary.",
        "البريد الإلكتروني للمستثمر الذي سمّى المستفيد.",
    ),
    "beneficiaries.name": (
        "Full legal name of the person as the investor entered it, in Latin letters as on their passport; the "
        "certificate prints it that way.",
        "الاسم القانوني الكامل للشخص كما أدخله المستثمر، بالحروف اللاتينية كما في جواز سفره؛ وتطبعه الشهادة بهذا الشكل.",
    ),
    "beneficiaries.email": (
        "Email of the person, optional; when it belongs to an account with a verified email and approved KYC the "
        "person shows as having a verified account. Never repeated for the same investor.",
        "البريد الإلكتروني للشخص، اختياري؛ وإذا كان لحساب موثّق البريد ومعتمد الهوية يظهر الشخص على أن لديه حساباً "
        "موثّقاً. ولا يتكرر لدى المستثمر نفسه.",
    ),
    "beneficiaries.relationship": (
        "Relationship to the investor, as the investor typed it (spouse, son, daughter…).",
        "صلة القرابة بالمستثمر كما كتبها المستثمر (زوج، ابن، ابنة…).",
    ),
    "beneficiaries.role": (
        "What the investor designated the person as: beneficiary, heir, authorized person or legal "
        "representative; printed on the certificate.",
        "الصفة التي حددها المستثمر للشخص: مستفيد أو وريث أو شخص مفوَّض أو ممثل قانوني؛ وتُطبع على الشهادة.",
    ),
    "beneficiaries.phone": (
        "Phone number of the person, optional.",
        "رقم هاتف الشخص، اختياري.",
    ),
    "beneficiaries.id_type": (
        "Type of the person's identity document: passport, national ID or trade license.",
        "نوع وثيقة هوية الشخص: جواز سفر أو بطاقة هوية وطنية أو رخصة تجارية.",
    ),
    "beneficiaries.id_number": (
        "Number of that identity document; the certificate can be issued only once it is entered.",
        "رقم وثيقة الهوية تلك؛ ولا تصدر الشهادة إلا بعد إدخاله.",
    ),
    "beneficiaries.id_copies": (
        "How many copies of the person's identity document (photo or PDF, at most 4) the investor uploaded; staff "
        "compare them with the claimant's own document.",
        "عدد نسخ وثيقة هوية الشخص (صورة أو PDF، 4 على الأكثر) التي رفعها المستثمر؛ ويقارنها الموظفون بوثيقة مقدّم "
        "المطالبة نفسه.",
    ),
    "beneficiaries.percent": (
        "The person's share, a whole percent from 0 to 100; an investor's register totals 100% or less. It "
        "applies to the investor's free units, and to the wallet balance when the coverage includes Wallet "
        "Balance or Full Portfolio.",
        "نصيب الشخص، نسبة صحيحة من 0 إلى 100؛ ومجموع سجل المستثمر 100% أو أقل. وتُطبَّق على وحدات المستثمر "
        "الحرة، وعلى رصيد المحفظة إذا شمل ما يغطيه رصيد المحفظة أو المحفظة الاستثمارية كاملة.",
    ),
    "beneficiaries.scope": (
        "What the investor ticked for the person: ownership rights, passive income, rental returns, wallet "
        "balance or the full portfolio. Their share of the units always goes to them; the wallet only with "
        "Wallet Balance or Full Portfolio.",
        "ما حدده المستثمر للشخص: حقوق الملكية أو الدخل السلبي أو عوائد الإيجار أو رصيد المحفظة أو المحفظة "
        "الاستثمارية كاملة. ونصيبه من الوحدات يذهب إليه دائماً؛ ورصيد المحفظة فقط مع رصيد المحفظة أو المحفظة كاملة.",
    ),
    "beneficiaries.trigger": (
        "The transfer condition the investor recorded (on verified death, after 12 months inactivity, an "
        "authorized transfer event, or manual); it records a wish: nothing moves until staff approve a claim.",
        "شرط النقل الذي سجّله المستثمر (عند ثبوت الوفاة، أو بعد 12 شهراً من عدم النشاط، أو حدث نقل مفوَّض، أو "
        "يدوياً)؛ وهو يسجّل رغبة: لا ينتقل شيء حتى يعتمد الموظفون مطالبة.",
    ),
    "beneficiaries.notes": (
        "The investor's notes or instructions for this person.",
        "ملاحظات المستثمر أو تعليماته لهذا الشخص.",
    ),
    "beneficiaries.certificate": (
        "Number of the person's own certificate of designation (CPB-XXXX-XXXX); the person quotes it when they "
        "claim.",
        "رقم شهادة التعيين الخاصة بالشخص (CPB-XXXX-XXXX)؛ ويذكره الشخص عند تقديم المطالبة.",
    ),
    "beneficiaries.version": (
        "Version of the certificate: it rises by one each time the investor changes something the certificate "
        "prints, so an older copy can be told from the current one.",
        "إصدار الشهادة: يزيد واحداً كلما غيّر المستثمر شيئاً تطبعه الشهادة، فتُميَّز النسخة الأقدم من الحالية.",
    ),
    "beneficiaries.date": (
        "When the investor added the person to the register.",
        "وقت إضافة المستثمر للشخص إلى السجل.",
    ),

    # ---- Family accounts ---------------------------------------------------------------------- #
    "family_accounts.ref": _ref("family member record", "لسجل فرد العائلة", "FAM"),
    "family_accounts.investor": (
        "Email of the investor who added this family member.",
        "البريد الإلكتروني للمستثمر الذي أضاف فرد العائلة هذا.",
    ),
    "family_accounts.member": (
        "Name of the family member as entered by the investor; the member has no login of their own.",
        "اسم فرد العائلة كما أدخله المستثمر؛ وليس للفرد حساب دخول خاص به.",
    ),
    "family_accounts.member_email": (
        "Email of the family member, to which family transfers are addressed.",
        "البريد الإلكتروني لفرد العائلة، وإليه تُوجَّه التحويلات العائلية.",
    ),
    "family_accounts.relationship": (
        "Relationship to the investor as they typed it (up to 40 characters).",
        "صلة القرابة بالمستثمر كما كتبها (حتى 40 حرفاً).",
    ),
    "family_accounts.status": (
        "Active, Pending or Suspended; only an active member receives a share of the investor's distributions.",
        "«نشط» أو «قيد الانتظار» أو «موقوف»؛ ولا يتلقى حصة من توزيعات المستثمر إلا الفرد النشط.",
    ),
    "family_accounts.access": (
        "Access level the investor recorded for the member, View only or Authorized; nothing on the platform "
        "depends on it yet.",
        "مستوى الصلاحية الذي سجله المستثمر للفرد، «اطلاع فقط» أو «مفوّض»؛ ولا يتوقف عليه شيء في المنصة حتى الآن.",
    ),
    "family_accounts.allocation": (
        "Percent of each distribution reaching the investor's wallet that is set aside for this member, rounded "
        "down to the cent; an investor's members total 100% or less.",
        "النسبة من كل توزيع يصل إلى محفظة المستثمر التي تُجنَّب لهذا الفرد، مقربة إلى الأدنى بالسنت؛ ومجموع نسب "
        "أفراد المستثمر 100% أو أقل.",
    ),
    "family_accounts.transferred": (
        "US dollars given to the member: the value of every family transfer delivered to them plus the set-aside returns the holder withdrew for them.",
        "المبلغ بالدولار الأمريكي الذي وصل إلى الفرد: قيمة كل تحويل عائلي سُلِّم إليه مضافاً إليها العوائد المجنّبة التي سحبها الحائز من أجله.",
        "Sum of the delivered family transfers linked to the member (their value) plus the withdrawals of the member's set-aside returns, a failed withdrawal left out. Read from those records, not from the account's stored total.",
        "مجموع التحويلات العائلية المُسلَّمة المرتبطة بالفرد (قيمتها) مضافاً إليه سحوبات عوائده المجنّبة، دون السحب الفاشل. يُقرأ من هذه السجلات لا من الإجمالي المخزَّن في الحساب.",
    ),
    "family_accounts.transfers": (
        "Number of transfers sent to this family member, in any status.",
        "عدد التحويلات المرسلة إلى فرد العائلة هذا، بأي حالة.",
        "Count of the transfers linked to this family account, delivered or not.",
        "عدد التحويلات المرتبطة بهذا الحساب العائلي، سُلّمت أم لا.",
    ),

    # ---- Certificates ------------------------------------------------------------------------- #
    "certificates.number": (
        "Number printed on the certificate: CERT-, the year of issue, four characters of the property's "
        "identifier and a random code.",
        "الرقم المطبوع على الشهادة: CERT- ثم سنة الإصدار ثم أربع خانات من معرّف العقار ثم رمز عشوائي.",
    ),
    "certificates.investor": (
        "Email of the investor the certificate is issued to.",
        "البريد الإلكتروني للمستثمر الصادرة باسمه الشهادة.",
    ),
    "certificates.property": (
        "Name of the property the certified units belong to; blank if the certificate is not linked to a "
        "property.",
        "اسم العقار الذي تتبع له الوحدات المشمولة بالشهادة؛ فارغ إذا لم تكن الشهادة مرتبطة بعقار.",
    ),
    "certificates.units": (
        "Number of units the certificate covers, taken from its purchase.",
        "عدد الوحدات التي تشملها الشهادة، مأخوذاً من عملية الشراء.",
    ),
    "certificates.value": (
        "Value of the certified units in US dollars, from the purchase, fees excluded; for an installment "
        "purchase, the full value including installments not yet paid.",
        "قيمة الوحدات المشمولة بالشهادة بالدولار الأمريكي من عملية الشراء دون الرسوم؛ ولشراء التقسيط القيمة "
        "الكاملة بما فيها الأقساط غير المسددة.",
    ),
    "certificates.purchase": (
        "Purchase the certificate was issued for, which opens it (units received by transfer have a purchase "
        "record of their own); blank if not linked.",
        "عملية الشراء التي صدرت لها الشهادة، ويفتحها (وللوحدات الواصلة بتحويل سجل شراء خاص بها)؛ فارغ إذا لم "
        "تكن مرتبطة.",
        *_linked("purchase", "عملية الشراء", "INV"),
    ),
    "certificates.transfer": (
        "Transfer that delivered the certified units, for units received as a gift, family transfer or "
        "inheritance; blank for units bought, and for part of an installment plan received by transfer.",
        "التحويل الذي أوصل الوحدات المشمولة بالشهادة، للوحدات الواصلة هديةً أو تحويلاً عائلياً أو ميراثاً؛ فارغ "
        "للوحدات المشتراة، ولجزء من خطة تقسيط وصل بتحويل.",
        "The transfer's own reference: TR- followed by 10 characters.",
        "مرجع التحويل الخاص به: TR- متبوعاً بعشر خانات.",
    ),
    "certificates.status": (
        "Provisional from issue; Final once the purchase is fully settled (paid, units issued, no installments "
        "outstanding, no units pledged to Nova Finance); Revoked by staff.",
        "«مؤقتة» منذ الإصدار، و«نهائية» بعد اكتمال تسوية الشراء (مدفوع، والوحدات صادرة، ولا أقساط مستحقة، ولا "
        "وحدات مرهونة لصالح Nova Finance)، و«ملغاة» من الموظفين.",
    ),
    "certificates.issued": (
        "Date the certificate was issued, once the purchase's payment was confirmed.",
        "تاريخ إصدار الشهادة بعد تأكيد دفع عملية الشراء.",
    ),
    "certificates.final": (
        "When the certificate became final; blank while provisional.",
        "وقت تحوّل الشهادة إلى نهائية؛ فارغ ما دامت مؤقتة.",
    ),
    "certificates.verification": (
        "Code anyone can use to check the certificate on the public verification page; its QR code carries it "
        "too.",
        "رمز يمكن لأي شخص استخدامه للتحقق من الشهادة في صفحة التحقق العامة، ويحمله أيضاً رمز الاستجابة السريعة "
        "المطبوع عليها.",
    ),

    # ---- Completed investments without a certificate ------------------------------------------ #
    "pending_certificates.ref": _ref("purchase", "لعملية الشراء", "INV"),
    "pending_certificates.date": (
        "When the purchase was made.",
        "وقت إجراء عملية الشراء.",
    ),
    "pending_certificates.investor": (
        "Email of the investor who made the purchase or received the units.",
        "البريد الإلكتروني للمستثمر الذي أجرى عملية الشراء أو تسلّم الوحدات.",
    ),
    "pending_certificates.property": (
        "Name of the property the units belong to.",
        "اسم العقار الذي تتبع له الوحدات.",
    ),
    "pending_certificates.units": (
        "Number of units in the purchase.",
        "عدد الوحدات في عملية الشراء.",
    ),
    "pending_certificates.value": (
        "Value of the units in US dollars, fees excluded; for an installment purchase, the full value including "
        "installments not yet paid.",
        "قيمة الوحدات بالدولار الأمريكي دون الرسوم؛ ولشراء التقسيط القيمة الكاملة بما فيها الأقساط غير المسددة.",
    ),
    "pending_certificates.channel": (
        "How the units were obtained: paid by card, crypto, wallet balance, Nova Sukuk or Pronova Token, or received from the secondary market, the liquidity market, a gift, family transfer, inheritance or plan split.",
        "كيف حصل المستثمر على الوحدات: دفعاً بالبطاقة أو العملات الرقمية أو رصيد المحفظة أو صكوك نوفا أو توكن برونوفا، أو من السوق الثانوي أو سوق السيولة أو هدية أو تحويل عائلي أو ميراث أو تقسيم خطة.",
    ),

    # ---- Commissions -------------------------------------------------------------------------- #
    "commissions.ref": _ref("commission", "للعمولة", "COM"),
    "commissions.date": (
        "When the commission was earned and credited to the broker's wallet, as the referred investor's payment "
        "settled.",
        "وقت استحقاق العمولة وإضافتها إلى محفظة الوسيط، عند تسوية دفعة المستثمر المحال.",
    ),
    "commissions.broker": (
        "Name of the broker who earned the commission, as on their broker profile.",
        "اسم الوسيط الذي استحق العمولة كما في ملفه.",
    ),
    "commissions.investor": (
        "Email of the referred investor whose payment earned the commission; blank if it is not linked to a "
        "purchase.",
        "البريد الإلكتروني للمستثمر المحال الذي استُحقت العمولة على دفعته؛ فارغ إذا لم تكن مرتبطة بعملية شراء.",
        "Taken from the purchase the commission was earned on.",
        "مأخوذ من عملية الشراء التي استُحقت عليها العمولة.",
    ),
    "commissions.property": (
        "Name of the property bought, as recorded with the commission.",
        "اسم العقار المشترى كما سُجّل مع العمولة.",
    ),
    "commissions.purchase": (
        "Purchase the commission was earned on, which opens it; blank if not linked.",
        "عملية الشراء التي استُحقت عليها العمولة، ويفتحها؛ فارغ إذا لم تكن مرتبطة.",
        *_linked("purchase", "عملية الشراء", "INV"),
    ),
    "commissions.tranche": (
        "Which payment earned it: the purchase itself (full price or down payment) or a later installment; Not "
        "recorded when the wallet entry does not say.",
        "الدفعة التي استُحقت عليها: الشراء نفسه (الثمن الكامل أو الدفعة المقدمة) أو قسط لاحق؛ و«غير مسجّل» إذا لم "
        "يبين قيد المحفظة ذلك.",
        "Read from the reference of the wallet entry that credited the commission: the purchase's identifier "
        "means the purchase, an installment's identifier means that installment.",
        "يُقرأ من مرجع قيد المحفظة الذي أضاف العمولة: معرّف عملية الشراء يعني الشراء، ومعرّف قسط يعني ذلك القسط.",
    ),
    "commissions.basis": (
        "The part of that payment the commission is worked out on, in US dollars, before fees and discounts: the "
        "full price or down payment, or the installment amount.",
        "الجزء من تلك الدفعة الذي تُحتسب عليه العمولة بالدولار الأمريكي، قبل الرسوم والخصومات: الثمن الكامل أو "
        "الدفعة المقدمة، أو مبلغ القسط.",
    ),
    "commissions.rate": (
        "Commission rate applied, in percent, fixed when earned: the property's broker rate, else the broker's "
        "own rate; blank on older records where it was not recorded.",
        "نسبة العمولة المطبقة، مثبتة وقت الاستحقاق: نسبة الوسيط المحددة للعقار، وإلا نسبة الوسيط نفسه؛ فارغة في "
        "السجلات القديمة التي لم تُسجَّل فيها.",
    ),
    "commissions.commission": (
        "Commission earned, in US dollars: the basis × the rate, rounded to the cent; paid by the platform on top, "
        "not taken from the investor or the property owner.",
        "العمولة المستحقة بالدولار الأمريكي: أساس الاحتساب × النسبة مقربة إلى السنت؛ تدفعها المنصة إضافةً، ولا "
        "تُقتطع من المستثمر أو مالك العقار.",
    ),
    "commissions.currency": (
        "Currency of the wallet entry that credited the commission.",
        "عملة قيد المحفظة الذي أضاف العمولة.",
        "The currency recorded on that wallet entry; USD when there is no entry or it records none.",
        "العملة المسجلة على ذلك القيد؛ وUSD إذا لم يوجد قيد أو لم تُسجَّل عليه عملة.",
    ),
    "commissions.status": (
        "Accrued when earned; Approved once staff approve it through an approval request; Paid when finance "
        "records the payout, or when the broker's completed withdrawals cover it after approval.",
        "«مستحقة» عند الاستحقاق، و«معتمد» بعد اعتماد الموظفين لها عبر طلب اعتماد، و«مدفوع» عندما تسجّل المالية "
        "صرفها أو تغطيها عمليات السحب المكتملة للوسيط بعد الاعتماد.",
    ),
    "commissions.approved": (
        "When the commission was approved; blank until approved.",
        "وقت اعتماد العمولة؛ فارغ حتى الاعتماد.",
    ),
    "commissions.paid_amount": (
        "Part of the commission the broker has cashed out, in US dollars: matched oldest first against the "
        "broker's completed withdrawals (it can be above 0 before approval), or all of it once finance records "
        "the payout.",
        "الجزء من العمولة الذي صرفه الوسيط بالدولار الأمريكي: يُطابَق بالأقدم أولاً مع عمليات السحب المكتملة "
        "للوسيط (وقد يتجاوز الصفر قبل الاعتماد)، أو العمولة كلها بعد أن تسجّل المالية صرفها.",
    ),
    "commissions.remaining": (
        "Part of the commission not cashed out yet, in US dollars.",
        "الجزء من العمولة الذي لم يُصرف بعد بالدولار الأمريكي.",
        "Commission less the amount paid.",
        "العمولة ناقص المبلغ المدفوع منها.",
    ),
    "commissions.paid_at": (
        "When the commission was paid: the processing date of the withdrawal that paid it, or when finance "
        "recorded the payout; blank until paid.",
        "وقت دفع العمولة: تاريخ تنفيذ عملية السحب التي صرفتها، أو وقت تسجيل المالية للصرف؛ فارغ حتى الدفع.",
    ),
    "commissions.payout": (
        "The broker's withdrawal that paid the commission out, which opens it; blank when no withdrawal is "
        "linked.",
        "عملية سحب الوسيط التي صرفت العمولة، ويفتحها؛ فارغ إذا لم تُربط بعملية سحب.",
        "The withdrawal's own reference: WD- followed by 10 characters.",
        "مرجع عملية السحب الخاص بها: WD- متبوعاً بعشر خانات.",
    ),
    "commissions.transfer_ref": (
        "Reference of the payout: the bank, blockchain or Stripe reference recorded on the withdrawal that paid "
        "the commission, else the reference staff entered when marking it paid; blank until paid or when none was "
        "recorded.",
        "مرجع عملية الصرف: المرجع البنكي أو مرجع البلوكشين أو مرجع Stripe المسجل على عملية السحب التي صرفت "
        "العمولة، وإلا المرجع الذي أدخله الموظفون عند تسجيلها مدفوعة؛ فارغ حتى الدفع أو إذا لم يُسجَّل مرجع.",
        "The payout reference recorded when the paying withdrawal was closed, else the reference staff entered "
        "when marking the commission paid (the broker's withdrawal reference).",
        "مرجع الصرف المسجل عند إغلاق عملية السحب التي صرفت العمولة، وإلا المرجع الذي أدخله الموظفون عند تسجيل "
        "العمولة مدفوعة (مرجع عملية سحب الوسيط).",
    ),
    "commissions.settlement": (
        "How the commission was settled: by a bank or crypto withdrawal, by a payout finance recorded, withdrawn "
        "by the broker before approval, partly withdrawn, or not paid yet.",
        "طريقة تسوية العمولة: بسحب بنكي أو بالعملات الرقمية، أو بصرف سجّلته المالية، أو سحبها الوسيط قبل "
        "الاعتماد، أو سحب جزءاً منها، أو لم تُصرف بعد.",
        "Paid: the method of the linked withdrawal, else recorded by finance. Not paid: withdrawn before approval "
        "when the amount paid covers the commission, partly when it is above 0, otherwise not paid yet.",
        "المدفوعة: طريقة عملية السحب المرتبطة، وإلا صرف سجّلته المالية. غير المدفوعة: «سحبها الوسيط قبل "
        "الاعتماد» إذا غطى المدفوع العمولة، و«سحب الوسيط جزءاً منها» إذا تجاوز الصفر، وإلا «لم تُصرف بعد».",
    ),
    "commissions.bank": (
        "Account the paying withdrawal went to, masked: a bank account, crypto wallet or Stripe payout account; "
        "blank when no withdrawal is linked.",
        "الحساب الذي ذهبت إليه عملية السحب التي صرفت العمولة، مخفياً: حساب بنكي أو محفظة عملات رقمية أو حساب صرف "
        "في Stripe؛ فارغ إذا لم تُربط بعملية سحب.",
        "Taken from the broker's withdrawal that paid the commission.",
        "مأخوذ من عملية سحب الوسيط التي صرفت العمولة.",
    ),
    "commissions.legacy": (
        "Yes for an older commission rebuilt from a wallet entry made before commission records existed; its "
        "basis is reconstructed and its rate may be blank.",
        "نعم للعمولة القديمة التي أُعيد بناؤها من قيد محفظة سابق لوجود سجلات العمولات؛ وأساس احتسابها مُعاد "
        "تقديره وقد تكون نسبتها فارغة.",
    ),

    # ---- Referrals ---------------------------------------------------------------------------- #
    "referrals.broker": (
        "Name of the broker whose referral link the investor registered through; the first broker linked is kept "
        "and never replaced.",
        "اسم الوسيط الذي سجّل المستثمر عبر رابط إحالته؛ ويبقى أول وسيط رُبط به ولا يُستبدل.",
        "Taken from the profile of the broker linked to the investor's account at registration.",
        "مأخوذ من ملف الوسيط المرتبط بحساب المستثمر عند التسجيل.",
    ),
    "referrals.name": (
        "Full name on the referred investor's profile; may be blank.",
        "الاسم الكامل في ملف المستثمر المحال؛ وقد يكون فارغاً.",
    ),
    "referrals.investor": (
        "Email of the referred investor's account.",
        "البريد الإلكتروني لحساب المستثمر المحال.",
    ),
    "referrals.joined": (
        "When the referred investor registered.",
        "وقت تسجيل المستثمر المحال.",
    ),
    "referrals.kyc": (
        "State of the investor's identity check: Pending, Submitted, Approved or Rejected; Not started when no "
        "check has begun.",
        "حالة التحقق من هوية المستثمر: «قيد الانتظار» أو «مقدم» أو «معتمد» أو «مرفوض»؛ و«لم يبدأ» إذا لم يبدأ أي "
        "تحقق.",
        "The status of the investor's identity check record, or Not started when there is none.",
        "حالة سجل التحقق من هوية المستثمر، أو «لم يبدأ» إذا لم يوجد سجل.",
    ),
    "referrals.properties": (
        "Number of different properties the investor bought units of from the offering.",
        "عدد العقارات المختلفة التي اشترى المستثمر وحداتها من الطرح.",
        f"Distinct properties among the investor's completed purchases, {_NOT_OFFERING[0]}.",
        f"العقارات المختلفة في عمليات شراء المستثمر المكتملة، {_NOT_OFFERING[1]}.",
    ),
    "referrals.property_names": (
        "Names of those properties; blank when the investor has bought none.",
        "أسماء تلك العقارات؛ فارغ إذا لم يشترِ المستثمر شيئاً.",
        "Names of the distinct properties counted in Properties bought.",
        "أسماء العقارات المختلفة المحتسبة في «العقارات المشتراة».",
    ),
    "referrals.purchases": (
        "Number of completed purchases the investor made from the offering.",
        "عدد عمليات الشراء المكتملة التي أجراها المستثمر من الطرح.",
        f"Count of the investor's completed purchases, {_NOT_OFFERING[0]}.",
        f"عدد عمليات شراء المستثمر المكتملة، {_NOT_OFFERING[1]}.",
    ),
    "referrals.invested": (
        "Value of the units the investor bought from the offering, in US dollars, fees excluded; installment "
        "purchases count at their full value.",
        "قيمة الوحدات التي اشتراها المستثمر من الطرح بالدولار الأمريكي دون الرسوم؛ وتُحتسب مشتريات التقسيط "
        "بقيمتها الكاملة.",
        "Sum over the same purchases of each one's value, or, for a plan the investor handed over whole, its "
        "value at that time.",
        "مجموع قيمة عمليات الشراء نفسها، أو قيمة الخطة وقت نقلها إذا نقلها المستثمر كاملة.",
    ),
    "referrals.commission": (
        "Commissions earned on this investor's payments, in US dollars, whatever their status.",
        "العمولات المستحقة على دفعات هذا المستثمر بالدولار الأمريكي، أياً كانت حالتها.",
        "Sum of the commissions linked to the investor's purchases: accrued, approved and paid.",
        "مجموع العمولات المرتبطة بعمليات شراء المستثمر: المستحقة والمعتمدة والمدفوعة.",
    ),

    # ---- Broker referrals (properties & clients) ---------------------------------------------- #
    "broker_leads.broker": (
        "Name of the broker who made the referral, as on their broker profile.",
        "اسم الوسيط الذي قدّم الإحالة كما في ملفه.",
    ),
    "broker_leads.kind": (
        "Client: a person the broker invited by email. Property: a property the broker brought, with its owner's "
        "details.",
        "عميل: شخص دعاه الوسيط بالبريد الإلكتروني. عقار: عقار قدّمه الوسيط مع بيانات مالكه.",
    ),
    "broker_leads.name": (
        "For a client, the invited person's name; for a property, its title as the broker entered it.",
        "للعميل: اسم الشخص المدعو؛ وللعقار: عنوانه كما أدخله الوسيط.",
    ),
    "broker_leads.email": (
        "For a client, the invited person's email; for a property, the owner's email, which may be blank.",
        "للعميل: البريد الإلكتروني للشخص المدعو؛ وللعقار: البريد الإلكتروني للمالك، وقد يكون فارغاً.",
    ),
    "broker_leads.status": (
        "Client: Invited, Joined (signed up through the link) or Cancelled. Property: Awaiting owner "
        "authorization, Under review, Owner contacted, then Listed or Not listed, or Withdrawn by the broker.",
        "العميل: «مدعو» أو «انضم» (سجّل عبر الرابط) أو «ملغي». العقار: «بانتظار تفويض المالك» ثم «قيد المراجعة» "
        "ثم «تم التواصل مع المالك» ثم «معروض» أو «لم يُدرج»، أو «منسحب» إذا سحبه الوسيط.",
    ),
    "broker_leads.property": (
        "Published property staff linked to a property referral, required before it can be marked listed; blank "
        "until linked, and for clients.",
        "العقار المنشور الذي ربطه الموظفون بإحالة العقار، وهو شرط لتسجيلها معروضة؛ فارغ حتى الربط، وللعملاء.",
    ),
    "broker_leads.date": (
        "When the broker made the referral.",
        "وقت تقديم الوسيط للإحالة.",
    ),
    "broker_leads.authorization": (
        "Owner's authorization to list a referred property: not yet, sent to the owner, signed authorization "
        "uploaded, or confirmed by the owner; not yet for clients.",
        "تفويض المالك بإدراج العقار المحال: لم يتم بعد، أو أُرسل إلى المالك، أو رُفع التفويض الموقّع، أو أكده "
        "المالك؛ ولم يتم بعد للعملاء.",
    ),
    "broker_leads.units_sold": (
        "Units sold from the offering of the linked property, to anyone, not only to investors the broker "
        "referred; 0 until a property is linked.",
        "الوحدات المباعة من طرح العقار المرتبط لأي مشترٍ، وليس فقط للمستثمرين الذين أحالهم الوسيط؛ صفر حتى ربط "
        "عقار.",
        "Sum of the units in completed purchases of that property, leaving out resales and test accounts.",
        "مجموع الوحدات في عمليات الشراء المكتملة لذلك العقار، دون إعادة البيع وحسابات الاختبار.",
    ),
    "broker_leads.sales": (
        "Value of those units in US dollars, fees excluded (installment purchases at full value); 0 until a "
        "property is linked.",
        "قيمة تلك الوحدات بالدولار الأمريكي دون الرسوم (مشتريات التقسيط بقيمتها الكاملة)؛ صفر حتى ربط عقار.",
        "Sum of the value of the same purchases.",
        "مجموع قيمة عمليات الشراء نفسها.",
    ),

    # ---- Support requests --------------------------------------------------------------------- #
    "tickets.reference": (
        "Ticket number shown to the requester and staff: TKT- followed by a sequence number.",
        "رقم الطلب الذي يراه مقدمه والموظفون: TKT- متبوعاً برقم تسلسلي.",
    ),
    "tickets.date": (
        "When the requester opened the ticket.",
        "وقت فتح مقدم الطلب له.",
    ),
    "tickets.requester": (
        "Email of the account that opened the ticket.",
        "البريد الإلكتروني للحساب الذي فتح الطلب.",
    ),
    "tickets.subject": (
        "Subject line the requester wrote.",
        "سطر الموضوع الذي كتبه مقدم الطلب.",
    ),
    "tickets.category": (
        "Topic the requester chose: Investment, Payments, Account, Technical or Other.",
        "الموضوع الذي اختاره مقدم الطلب: استثمار أو مدفوعات أو الحساب أو تقني أو أخرى.",
    ),
    "tickets.priority": (
        "Urgency the requester chose when opening it: Low (the default), Medium or High.",
        "درجة الإلحاح التي اختارها مقدم الطلب عند فتحه: منخفضة (الافتراضية) أو متوسطة أو عالية.",
    ),
    "tickets.status": (
        "Open, Pending or Resolved, set by staff; a reply from the requester sets it back to Open.",
        "«مفتوح» أو «قيد الانتظار» أو «محلول» يضعها الموظفون؛ ورد مقدم الطلب يعيده إلى «مفتوح».",
    ),
    "tickets.assignee": (
        "Email of the staff member who owns the ticket; blank when unassigned.",
        "البريد الإلكتروني للموظف المسؤول عن الطلب؛ فارغ إذا لم يُسنَد لأحد.",
    ),
    "tickets.first_response": (
        "When staff first replied in the conversation; blank until a staff reply.",
        "وقت أول رد من الموظفين في المحادثة؛ فارغ حتى يرد أحدهم.",
    ),
    "tickets.closed": (
        "When the ticket was last marked resolved, cleared if it is reopened; for tickets resolved before close "
        "times were recorded, their last update time.",
        "وقت آخر تحويل للطلب إلى «محلول»، ويُمسح إذا أُعيد فتحه؛ وللطلبات المحلولة قبل بدء تسجيل وقت الإغلاق، وقت "
        "آخر تحديث لها.",
    ),
    "tickets.linked": (
        "Reference of the record staff linked to the ticket (such as a payment, withdrawal or purchase), which "
        "opens it; blank if none.",
        "مرجع السجل الذي ربطه الموظفون بالطلب (مثل دفعة أو عملية سحب أو شراء)، ويفتحه؛ فارغ إذا لم يُربط شيء.",
    ),
}
