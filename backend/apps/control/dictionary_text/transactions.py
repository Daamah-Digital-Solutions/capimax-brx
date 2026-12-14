"""Dictionary text for the datasets in datasets/transactions.py (M14-C1)."""
from __future__ import annotations


def _ref(prefix: str, noun_en: str, of_ar: str) -> tuple[str, str, str, str]:
    """A record's own permanent reference, built from its unique identifier."""
    return (
        f"The {noun_en}'s permanent reference ({prefix}-…), the same on every screen, report and file.",
        f"المرجع الدائم {of_ar} ({prefix}-…)، وهو نفسه في كل شاشة وتقرير وملف.",
        f"{prefix}- followed by the first 12 characters of the {noun_en}'s unique identifier, in capitals; "
        "it never changes.",
        f"البادئة {prefix}- متبوعة بأول 12 حرفاً من المعرّف الفريد {of_ar} بأحرف كبيرة، ولا يتغير أبداً.",
    )


# How a value read from a linked record is obtained (repeated across sources).
_PROPERTY = ("Read from the property's record.", "يُقرأ من سجل العقار.")
_WALLET_OWNER = ("Read from the account that owns the wallet.", "يُقرأ من الحساب المالك للمحفظة.")
_CHAIN_WALLET = ("Read from the owner's blockchain wallet.", "يُقرأ من محفظة البلوكشين الخاصة بالمالك.")
_DEVELOPER = (
    "The property's developer: the company name, else the contact name; blank when the property has no "
    "developer account.",
    "مطور العقار: اسم الشركة، وإلا اسم جهة الاتصال؛ فارغ إذا لم يكن للعقار حساب مطور.",
    "Read from the developer account linked to the property: its company name, or its contact name when the "
    "company name is empty.",
    "يُقرأ من حساب المطور المرتبط بالعقار: اسم الشركة، أو اسم جهة الاتصال إذا كان اسم الشركة فارغاً.",
)

DATASETS = {
    "installment_plans": (
        "One row per installment plan: an investor's financing of units in one property, a down payment then a "
        "schedule of installments, with the plan total and what has been paid, is still owed and is overdue.",
        "صف لكل خطة تقسيط: تمويل مستثمر لوحدات في عقار واحد بدفعة مقدمة ثم جدول أقساط، مع إجمالي الخطة وما سُدد "
        "منها وما بقي وما تأخر.",
    ),
    "payments": (
        "One row per charge through a payment gateway (Stripe for cards, NOWPayments for crypto) for a purchase, "
        "an installment or a wallet top-up: amount due and received, currency and rate, status and reconciliation. "
        "Payments from the wallet balance are not listed.",
        "صف لكل عملية تحصيل عبر بوابة دفع (Stripe للبطاقات وNOWPayments للعملات الرقمية) لعملية شراء أو قسط أو "
        "شحن محفظة: المبلغ المطلوب والمستلم، والعملة وسعر الصرف، والحالة والمطابقة. ولا يظهر هنا الدفع من رصيد "
        "المحفظة.",
    ),
    "deposits": (
        "One row per wallet top-up: who requested it, how the money is paid in (card, crypto or bank transfer), "
        "the amount credited, the gateway payment or platform bank account, whether and when it was credited, and "
        "its reconciliation.",
        "صف لكل عملية شحن محفظة: من طلبها، وطريقة دفع المال (بطاقة أو عملات رقمية أو تحويل بنكي)، والمبلغ المضاف، "
        "ودفعة البوابة أو حساب المنصة البنكي، وهل أُضيف المبلغ ومتى، ونتيجة المطابقة.",
    ),
    "withdrawals": (
        "One row per request by a client to withdraw money from their wallet: the amount (taken from the wallet "
        "when requested), the method and account it goes to, how and when it was paid out or why it failed, and "
        "its reconciliation.",
        "صف لكل طلب من عميل لسحب أموال من محفظته: المبلغ (يُخصم من المحفظة عند الطلب)، والطريقة والحساب الذي "
        "يذهب إليه، وكيف ومتى صُرف أو سبب فشله، ونتيجة المطابقة.",
    ),
    "wallets": (
        "One row per account's money wallet on the platform: what is available, what is reserved for withdrawals "
        "not yet paid out, the totals of its entries, and the owner's blockchain wallet.",
        "صف لمحفظة أموال كل حساب على المنصة: المتاح، والمحجوز لطلبات سحب لم تُصرف بعد، ومجاميع قيودها، ومحفظة "
        "البلوكشين الخاصة بالمالك.",
    ),
    "bank_accounts": (
        "One row per bank account a client registered to receive withdrawals: the owner, the bank, the masked "
        "account details, whether it is verified or the default, and how many withdrawals used it.",
        "صف لكل حساب بنكي سجله عميل لاستلام السحوبات: المالك، والبنك، وبيانات الحساب المقنّعة، وهل هو موثق أو "
        "افتراضي، وعدد السحوبات التي تمت عليه.",
    ),
    "chain_wallets": (
        "One row per blockchain wallet the platform holds for an account on its behalf: its address and network, "
        "the properties and units it holds in the platform's records, and its recorded blockchain transactions.",
        "صف لكل محفظة بلوكشين تحفظها المنصة لحساب نيابة عنه: عنوانها وشبكتها، والعقارات والوحدات التي تملكها في "
        "سجلات المنصة، ومعاملات البلوكشين المسجلة لها.",
    ),
}

FIELDS = {
    # ------------------------------------------------------------------ purchases
    "purchases.ref": _ref("INV", "purchase", "لعملية الشراء"),
    "purchases.date": (
        "When the purchase was recorded: when the buyer placed it, before the payment was confirmed; for units "
        "bought on a market, received or split off a plan, when they reached the buyer.",
        "وقت تسجيل عملية الشراء: عند تقديم المشتري لها وقبل تأكيد الدفع؛ وللوحدات المشتراة من السوق أو المستلمة "
        "أو المقسومة من خطة: وقت وصولها إلى المشتري.",
    ),
    "purchases.investor": (
        "E-mail of the account that bought or received the units.",
        "البريد الإلكتروني للحساب الذي اشترى الوحدات أو استلمها.",
        "Read from the buyer's account.",
        "يُقرأ من حساب المشتري.",
    ),
    "purchases.residence": (
        "The buyer's country of residence; blank when neither their identity verification nor their profile names "
        "a country.",
        "دولة إقامة المشتري؛ فارغة إذا لم يذكر التحقق من هويته ولا ملفه الشخصي أي دولة.",
        "The country on the buyer's identity verification (KYC), else the country on their profile.",
        "الدولة المسجلة في التحقق من هوية المشتري، وإلا الدولة المسجلة في ملفه الشخصي.",
    ),
    "purchases.property": (
        "Name of the property whose units were bought.",
        "اسم العقار الذي اشتُريت وحداته.",
        *_PROPERTY,
    ),
    "purchases.property_country": (
        "Country where the property is located; blank when it is not set on the property.",
        "الدولة التي يقع فيها العقار؛ فارغة إذا لم تُحدد في سجل العقار.",
        *_PROPERTY,
    ),
    "purchases.developer": _DEVELOPER,
    "purchases.channel": (
        "How the purchase was paid (card, crypto, Pronova Token, Nova Sukuk or wallet balance) or how the units came (secondary market, liquidity market, gift, family transfer, inheritance, or a part split off an installment plan). A bank transfer only tops up a wallet, so it never appears here.",
        "طريقة دفع عملية الشراء (بطاقة، عملات رقمية، توكن برونوفا، صكوك نوفا، أو رصيد المحفظة) أو طريقة وصول الوحدات (السوق الثانوي، سوق السيولة، هدية، تحويل عائلي، ميراث، أو جزء مقسوم من خطة تقسيط). التحويل البنكي يشحن المحفظة فقط، فلا يظهر هنا.",
    ),
    "purchases.unit_price": (
        "Price of one unit on this purchase, in US dollars: the property's unit price when bought from the "
        "offering (a part split off a plan keeps it); for units bought on a market or received, the amount "
        "recorded for them divided by the units.",
        "سعر الوحدة الواحدة في هذه العملية بالدولار الأمريكي: سعر وحدة العقار عند الشراء من الطرح (ويحتفظ به "
        "الجزء المقسوم من خطة)؛ وللوحدات المشتراة من السوق أو المستلمة: المبلغ المسجل لها مقسوماً على عدد الوحدات.",
    ),
    "purchases.value": (
        "Value of the units on this purchase, in US dollars, before fees: units × unit price from the offering, "
        "or the amount recorded for units bought on a market or received; for a plan later handed over whole, the "
        "value it had then.",
        "قيمة الوحدات في هذه العملية بالدولار الأمريكي قبل الرسوم: الوحدات × سعر الوحدة عند الشراء من الطرح، أو "
        "المبلغ المسجل للوحدات المشتراة من السوق أو المستلمة؛ ولخطة انتقلت لاحقاً كاملة: قيمتها وقت الانتقال.",
        "The value frozen when the whole plan passed to someone else, if it did; otherwise the purchase's own "
        "value.",
        "القيمة المثبتة وقت انتقال الخطة كاملة إلى غيره إن حدث ذلك، وإلا قيمة العملية نفسها.",
    ),
    "purchases.fees": (
        "Fee paid on top of the units' value, in US dollars: the property's platform and management fees, or for "
        "an installment plan the installment fee on its down payment; a part split off a plan carries its share; "
        "market and received units carry none.",
        "الرسوم المدفوعة فوق قيمة الوحدات بالدولار الأمريكي: رسوم المنصة والإدارة للعقار، أو رسوم التقسيط على "
        "الدفعة المقدمة لخطة التقسيط؛ والجزء المقسوم من خطة يحمل حصته منها؛ ولا رسوم مسجلة هنا للوحدات المشتراة "
        "من السوق أو المستلمة.",
    ),
    "purchases.discount": (
        "Discount taken off what the buyer paid, in US dollars: the Pronova discount, or the reinvestment discount "
        "when returns were reinvested (a part split off a plan carries its share); zero otherwise. The units' "
        "value is unchanged.",
        "الخصم من المبلغ الذي دفعه المشتري بالدولار الأمريكي: خصم Pronova، أو خصم إعادة الاستثمار عند إعادة "
        "استثمار العوائد (والجزء المقسوم من خطة يحمل حصته منه)؛ وصفر في غير ذلك. ولا تتغير قيمة الوحدات.",
    ),
    "purchases.installment": (
        "Yes when the purchase is paid through an installment plan: a down payment at purchase and the rest in "
        "installments.",
        "نعم إذا كانت عملية الشراء بخطة تقسيط: دفعة مقدمة عند الشراء والباقي على أقساط.",
    ),
    "purchases.status": (
        "Where the purchase's payment stands: pending (placed, not paid), processing (a card or crypto charge "
        "started, awaiting the gateway), completed (paid; for a plan, its down payment) or failed (not paid, "
        "expired or refunded).",
        "وضع دفع عملية الشراء: قيد الانتظار (قُدّمت ولم تُدفع)، قيد التنفيذ (بدأ الدفع بالبطاقة أو العملات "
        "الرقمية بانتظار بوابة الدفع)، مكتمل (دُفعت، ولخطة التقسيط دفعتها المقدمة)، أو فشل (لم تُدفع أو انتهت "
        "صلاحيتها أو استُردت).",
    ),
    "purchases.refunded": (
        "When what the buyer paid was returned to their wallet because the payment arrived too late: after the "
        "purchase expired, or after the price reservation when the price had changed or the units were gone; "
        "blank if not refunded.",
        "وقت إعادة ما دفعه المشتري إلى محفظته لأن الدفعة وصلت متأخرة: بعد انتهاء صلاحية العملية، أو بعد انتهاء "
        "حجز السعر وقد تغيّر السعر أو نفدت الوحدات؛ فارغ إذا لم تُسترد.",
    ),

    # ------------------------------------------------------------------ installment plans
    "installment_plans.ref": _ref("PLN", "plan", "للخطة"),
    "installment_plans.investor": (
        "E-mail of the plan's current holder, who owes its remaining installments; once a whole plan changes "
        "hands, the new holder.",
        "البريد الإلكتروني لحامل الخطة الحالي الذي تقع عليه أقساطها المتبقية؛ وبعد انتقال الخطة كاملة: الحامل "
        "الجديد.",
        "Read from the account holding the plan.",
        "يُقرأ من الحساب الذي يحمل الخطة.",
    ),
    "installment_plans.property": (
        "Name of the property the plan finances.",
        "اسم العقار الذي تموّله الخطة.",
        *_PROPERTY,
    ),
    "installment_plans.total": (
        "The plan's full value in US dollars: its units × the unit price locked at the start, equal to the down "
        "payment plus all installments; fees are not included.",
        "القيمة الكاملة للخطة بالدولار الأمريكي: وحداتها × سعر الوحدة المثبت عند بدايتها، وتساوي الدفعة المقدمة مع "
        "كل الأقساط؛ ولا تشمل الرسوم.",
    ),
    "installment_plans.down": (
        "The part of the plan total paid upfront to start the plan, in US dollars, before its fee; it is not one "
        "of the installments.",
        "الجزء من إجمالي الخطة الذي يُدفع مقدماً لبدئها، بالدولار الأمريكي وقبل رسومه؛ وليس من الأقساط.",
    ),
    "installment_plans.count": (
        "Number of installments in the plan's schedule after the down payment.",
        "عدد الأقساط في جدول الخطة بعد الدفعة المقدمة.",
    ),
    "installment_plans.frequency": (
        "How often an installment falls due: monthly or quarterly.",
        "دورية استحقاق الأقساط: شهري أو ربع سنوي.",
    ),
    "installment_plans.paid": (
        "Installments paid on the plan so far, in US dollars, without the down payment or fees; a plan split off "
        "another one includes its share of the installments paid before the split.",
        "الأقساط المسددة على الخطة حتى الآن بالدولار الأمريكي، دون الدفعة المقدمة أو الرسوم؛ والخطة المقسومة من "
        "خطة أخرى تشمل حصتها من الأقساط المسددة قبل التقسيم.",
        "Sum of the amounts of the plan's installments marked paid.",
        "مجموع مبالغ أقساط الخطة المسجلة كمدفوعة.",
    ),
    "installment_plans.outstanding": (
        "Installments still to pay on an active plan, in US dollars, without fees; zero for a plan that is a "
        "draft, completed, cancelled or defaulted.",
        "الأقساط المتبقية على خطة نشطة بالدولار الأمريكي، دون الرسوم؛ وصفر للخطة المسودة أو المكتملة أو الملغاة "
        "أو المتعثرة.",
        "Sum of the plan's pending and missed installments, counted only while the plan is active.",
        "مجموع أقساط الخطة قيد الانتظار والمتأخرة، ولا تُحسب إلا ما دامت الخطة نشطة.",
    ),
    "installment_plans.overdue": (
        "The part still to pay that is past its due date, in US dollars (an installment due today is not late "
        "yet); zero unless the plan is active.",
        "الجزء المتبقي الذي تجاوز تاريخ استحقاقه بالدولار الأمريكي (القسط المستحق اليوم لا يُعد متأخراً بعد)؛ "
        "وصفر ما لم تكن الخطة نشطة.",
        "Sum of the plan's pending and missed installments due before today, counted only while the plan is "
        "active.",
        "مجموع أقساط الخطة قيد الانتظار والمتأخرة المستحقة قبل اليوم، ولا تُحسب إلا ما دامت الخطة نشطة.",
    ),
    "installment_plans.status": (
        "Where the plan stands: draft (created, down payment not received), active (installments running), "
        "completed (all paid), defaulted (stopped for missed installments) or cancelled (down payment refunded; it "
        "never started).",
        "وضع الخطة: مسودة (أُنشئت ولم تصل الدفعة المقدمة)، نشط (الأقساط جارية)، مكتمل (سُددت كلها)، متعثر (أُوقفت "
        "لتأخر الأقساط)، أو ملغي (استُردت الدفعة المقدمة ولم تبدأ الخطة).",
    ),
    "installment_plans.created": (
        "When the plan was created: at checkout, before the down payment was received, or when it was split off "
        "another plan.",
        "وقت إنشاء الخطة: عند الشراء وقبل وصول الدفعة المقدمة، أو عند تقسيمها من خطة أخرى.",
    ),

    # ------------------------------------------------------------------ installments
    "installments.ref": _ref("IPM", "installment", "للقسط"),
    "installments.property": (
        "Name of the property the installment's plan finances.",
        "اسم العقار الذي تموّله خطة القسط.",
        "Read from the property of the installment's plan.",
        "يُقرأ من عقار خطة القسط.",
    ),
    "installments.plan": (
        "Reference (PLN-…) of the installment plan the installment belongs to.",
        "مرجع خطة التقسيط (PLN-…) التي ينتمي إليها القسط.",
        "The permanent reference of the installment's plan, as shown on the plan.",
        "المرجع الدائم لخطة القسط كما يظهر في الخطة.",
    ),
    "installments.sequence": (
        "The installment's number in its plan's schedule, starting at 1 for the first installment after the down "
        "payment.",
        "رقم القسط في جدول خطته، بدءاً من 1 لأول قسط بعد الدفعة المقدمة.",
    ),
    "installments.due": (
        "Date by which the installment is to be paid; once it passes unpaid, the installment is overdue (one due "
        "today is not late yet).",
        "التاريخ الذي يُسدد القسط بحلوله؛ وإذا مرّ دون سداد صار القسط متأخراً (المستحق اليوم لا يُعد متأخراً بعد).",
    ),
    "installments.amount": (
        "The installment's amount in US dollars, before its fee; a plan's last installment can differ by a few "
        "cents, as it absorbs the rounding.",
        "مبلغ القسط بالدولار الأمريكي قبل رسومه؛ وقد يختلف آخر قسط في الخطة ببضعة سنتات لأنه يستوعب فروق التقريب.",
    ),
    "installments.fee": (
        "Installment fee charged with the installment, in US dollars: the plan's fee rate applied to its amount; "
        "zero on plans without an installment fee.",
        "رسوم التقسيط المحصلة مع القسط بالدولار الأمريكي: نسبة رسوم الخطة مطبقة على مبلغه؛ وصفر في الخطط التي بلا "
        "رسوم تقسيط.",
    ),
    "installments.status": (
        "Where the installment stands: pending (not paid yet), paid, missed (its due date passed while unpaid) or "
        "cancelled (voided when its plan was cancelled or defaulted).",
        "وضع القسط: قيد الانتظار (لم يُسدد بعد)، مدفوع، متأخر (مرّ تاريخ استحقاقه دون سداد)، أو ملغي (أُلغي بإلغاء "
        "خطته أو تعثرها).",
    ),
    "installments.paid_at": (
        "When the installment was paid; blank while it is unpaid.",
        "وقت سداد القسط؛ فارغ ما دام لم يُسدد.",
    ),
    "installments.days_overdue": (
        "Days the installment is past its due date while unpaid on an active plan; 0 when it is paid or "
        "cancelled, not yet due or due today, or its plan is not active.",
        "عدد الأيام التي تجاوز فيها القسط تاريخ استحقاقه وهو غير مسدد في خطة نشطة؛ و0 إذا كان مسدداً أو ملغياً، أو "
        "لم يستحق بعد أو يستحق اليوم، أو كانت خطته غير نشطة.",
        "Today's date minus the due date, for a pending or missed installment of an active plan due before today; "
        "otherwise 0.",
        "تاريخ اليوم ناقص تاريخ الاستحقاق، للقسط قيد الانتظار أو المتأخر في خطة نشطة والمستحق قبل اليوم؛ وإلا 0.",
    ),
    "installments.aging": (
        "How late an unpaid installment is, in bands of days past due: not overdue, 1–30, 31–60, 61–90 or over "
        "90 days.",
        "مدى تأخر القسط غير المسدد في شرائح حسب أيام التأخير: غير متأخر، 1–30، 31–60، 61–90، أو أكثر من 90 يوماً.",
        "Not overdue when the installment is paid or cancelled, its plan is not active, or it is due today or "
        "later; otherwise banded by the days since its due date: up to 30, 31–60, 61–90, over 90.",
        "غير متأخر إذا كان القسط مسدداً أو ملغياً، أو خطته غير نشطة، أو يستحق اليوم أو بعده؛ وإلا يُصنف حسب الأيام "
        "منذ تاريخ استحقاقه: حتى 30، و31–60، و61–90، وأكثر من 90.",
    ),

    # ------------------------------------------------------------------ payments register
    "payments.ref": _ref("PAY", "payment", "للدفعة"),
    "payments.date": (
        "When the charge was started on the platform, before the gateway confirmed anything.",
        "وقت بدء عملية التحصيل على المنصة، قبل أي تأكيد من بوابة الدفع.",
    ),
    "payments.payer": (
        "Who made the payment: the buyer, the owner of the wallet topped up, or — for an installment — the plan's holder when it was charged (blank when the plan changed hands after it).",
        "من سدّد الدفعة: المشتري، أو صاحب المحفظة المشحونة، أو — للقسط — حامل الخطة وقت تحصيله (فارغ إذا انتقلت الخطة بعده).",
        "For an installment charge, the plan's holder if they already held the plan when the charge was created, else blank (the records keep no earlier holder); otherwise the buyer of the linked purchase, else the account of the linked top-up.",
        "لتحصيل قسط: حامل الخطة إن كان يحملها عند إنشاء التحصيل، وإلا يبقى فارغاً (لا تحفظ السجلات حاملاً سابقاً)؛ وفي غير ذلك مشتري عملية الشراء المرتبطة، وإلا صاحب عملية الشحن المرتبطة.",
    ),
    "payments.purchase": (
        "Reference (INV-…) of the purchase the charge belongs to (for an installment, the plan's original "
        "purchase); blank for a wallet top-up.",
        "مرجع عملية الشراء (INV-…) التي تتبعها عملية التحصيل (وللقسط: عملية الشراء الأصلية للخطة)؛ فارغ لشحن "
        "المحفظة.",
        "The permanent reference of the linked purchase, as shown on the purchase.",
        "المرجع الدائم لعملية الشراء المرتبطة كما يظهر في عملية الشراء.",
    ),
    "payments.plan": (
        "Reference (PLN-…) of the installment plan when the charge paid an installment, or paid off all the "
        "remaining ones; blank otherwise.",
        "مرجع خطة التقسيط (PLN-…) إذا كانت عملية التحصيل لسداد قسط أو لسداد كل الأقساط المتبقية؛ فارغ في غير ذلك.",
        "The plan of the installment the charge is linked to.",
        "خطة القسط المرتبط بعملية التحصيل.",
    ),
    "payments.deposit": (
        "Reference (DEP-…) of the wallet top-up the charge funded; blank for purchases and installments.",
        "مرجع شحن المحفظة (DEP-…) الذي موّلته عملية التحصيل؛ فارغ للشراء والأقساط.",
        "The permanent reference of the linked top-up, as shown on the top-up.",
        "المرجع الدائم لعملية الشحن المرتبطة كما يظهر في عملية الشحن.",
    ),
    "payments.purpose": (
        "What the charge paid for: a wallet top-up, an installment, a purchase, or other when it is linked to "
        "none of them.",
        "الغرض من عملية التحصيل: شحن المحفظة، أو قسط، أو شراء، أو أخرى إذا لم ترتبط بأي منها.",
        "Wallet top-up when linked to a top-up; else installment when linked to an installment; else purchase "
        "when linked to a purchase; else other.",
        "شحن المحفظة إذا ارتبطت بعملية شحن؛ وإلا قسط إذا ارتبطت بقسط؛ وإلا شراء إذا ارتبطت بعملية شراء؛ وإلا أخرى.",
    ),
    "payments.provider": (
        "The payment gateway that processed the charge: Stripe for cards or NOWPayments for crypto.",
        "بوابة الدفع التي عالجت عملية التحصيل: Stripe للبطاقات أو NOWPayments للعملات الرقمية.",
    ),
    "payments.external": (
        "The charge's identifier at the gateway (the Stripe payment intent or the NOWPayments payment id), to look "
        "it up there; blank until the gateway has issued one.",
        "معرّف عملية التحصيل لدى بوابة الدفع (نية الدفع في Stripe أو رقم الدفعة في NOWPayments) للبحث عنها هناك؛ "
        "فارغ حتى تصدره البوابة.",
        "The Stripe payment intent id, else the NOWPayments payment id.",
        "معرّف نية الدفع في Stripe، وإلا رقم الدفعة في NOWPayments.",
    ),
    "payments.amount": (
        "What the client was asked to pay, in US dollars: a purchase's price (the down payment for an installment "
        "plan) with its fee less any discount, an installment with its fee (all remaining ones for a payoff), or "
        "the top-up amount.",
        "المبلغ المطلوب من العميل بالدولار الأمريكي: سعر الشراء (أو الدفعة المقدمة لخطة التقسيط) مع رسومه ناقص أي "
        "خصم، أو القسط مع رسومه (وكل الأقساط المتبقية عند السداد المبكر)، أو مبلغ الشحن.",
    ),
    "payments.currency": (
        "Currency the client paid in: the coin for a crypto payment once the gateway reports it, otherwise US "
        "dollars.",
        "العملة التي دفع بها العميل: العملة الرقمية لدفعات العملات الرقمية بعد أن تبلغ بها البوابة، وإلا الدولار "
        "الأمريكي.",
        "The coin recorded on the payment, else the payment's own currency, in capitals.",
        "العملة الرقمية المسجلة على الدفعة، وإلا عملة الدفعة نفسها، بأحرف كبيرة.",
    ),
    "payments.pay_amount": (
        "For crypto, the amount of the coin the gateway asked for (its quote for the amount due); what actually "
        "arrived can differ. Blank for card payments and until the gateway reports it.",
        "للعملات الرقمية: كمية العملة التي طلبتها البوابة (عرض سعرها للمبلغ المطلوب)، وقد يختلف ما وصل فعلياً. "
        "فارغ لدفعات البطاقة وحتى تبلغ به البوابة.",
    ),
    "payments.fx_rate": (
        "US dollars per one unit of the paid currency: for crypto, the gateway's quote (amount due ÷ coin amount "
        "asked), fixed when the payment was opened; 1 for US dollars. Blank until the payment succeeds.",
        "عدد الدولارات الأمريكية مقابل وحدة واحدة من عملة الدفع: للعملات الرقمية عرض سعر البوابة (المبلغ المطلوب ÷ "
        "كمية العملة المطلوبة) المثبت عند فتح الدفعة؛ و1 للدولار. فارغ حتى تنجح الدفعة.",
    ),
    "payments.fx_date": (
        "Date of that rate: for crypto, the day the payment was opened (the gateway's quote); for US dollars, the "
        "day the payment succeeded. Blank until the payment succeeds.",
        "تاريخ ذلك السعر: للعملات الرقمية يوم فتح الدفعة (عرض سعر البوابة)؛ وللدولار يوم نجاح الدفعة. فارغ حتى "
        "تنجح الدفعة.",
    ),
    "payments.status": (
        "Where the charge stands: pending (not paid yet), succeeded (the gateway confirmed the money) or failed "
        "(declined, expired, crypto paid short, or sent back by NOWPayments before it succeeded); a refund after "
        "success does not change it.",
        "وضع عملية التحصيل: قيد الانتظار (لم تُدفع بعد)، ناجح (أكدت البوابة وصول المال)، أو فشل (رُفضت أو انتهت "
        "صلاحيتها، أو وصلت عملات رقمية أقل من المبلغ المطلوب، أو ردّتها NOWPayments قبل نجاحها)؛ ولا يغيّره "
        "استرداد يتم بعد النجاح.",
    ),
    "payments.executed": (
        "When the payment first succeeded, set once and never moved so a closed period does not change; for "
        "payments that succeeded before this was recorded, the time of their last change. Blank until it "
        "succeeds.",
        "وقت نجاح الدفعة أول مرة، ويُسجل مرة واحدة ولا يتغير فلا تتبدل فترة أُغلقت؛ وللدفعات التي نجحت قبل بدء "
        "تسجيله: وقت آخر تعديل عليها. فارغ حتى تنجح.",
    ),
    "payments.events": (
        "Number of verified notifications the gateway sent about this payment (status updates, refunds, disputes), "
        "repeated deliveries included.",
        "عدد الإشعارات الموثقة التي أرسلتها بوابة الدفع بشأن هذه الدفعة (تحديثات الحالة والاستردادات والاعتراضات)، "
        "بما فيها المكرر.",
        "Count of the gateway notifications linked to the payment.",
        "عدد إشعارات البوابة المرتبطة بالدفعة.",
    ),

    # ------------------------------------------------------------------ deposits
    "deposits.ref": _ref("DEP", "top-up", "لعملية الشحن"),
    "deposits.date": (
        "When the client requested the top-up.",
        "وقت طلب العميل لعملية الشحن.",
    ),
    "deposits.party": (
        "E-mail of the account the top-up is credited to.",
        "البريد الإلكتروني للحساب الذي يُضاف إليه الشحن.",
        "Read from the account that requested the top-up.",
        "يُقرأ من الحساب الذي طلب الشحن.",
    ),
    "deposits.method": (
        "How the client pays the money in: card, crypto or bank transfer.",
        "طريقة دفع العميل للمبلغ: بطاقة أو عملات رقمية أو تحويل بنكي.",
    ),
    "deposits.target": (
        "Which balance the top-up credits: the client's wallet balance, or a liquidity provider's balance for "
        "buying on the liquidity market.",
        "الرصيد الذي يُضاف إليه الشحن: رصيد محفظة العميل، أو رصيد مزود السيولة للشراء من سوق السيولة.",
    ),
    "deposits.payment": (
        "Reference (PAY-…) of the gateway payment that funds the top-up, the latest one if several were started; "
        "blank for a bank transfer.",
        "مرجع دفعة البوابة (PAY-…) التي تموّل الشحن، والأحدث منها إن بدأت أكثر من دفعة؛ فارغ للتحويل البنكي.",
        "The most recently created gateway payment linked to the top-up.",
        "أحدث دفعة بوابة أُنشئت مرتبطة بعملية الشحن.",
    ),
    "deposits.account": (
        "The platform bank account the bank transfer was received in: the default deposit account unless staff "
        "recorded another when confirming it; blank for card and crypto.",
        "حساب المنصة البنكي الذي وصل إليه التحويل: حساب الإيداع الافتراضي ما لم يسجل الموظفون حساباً آخر عند "
        "تأكيده؛ فارغ للبطاقة والعملات الرقمية.",
        "Read from the platform bank account linked to the top-up.",
        "يُقرأ من حساب المنصة البنكي المرتبط بعملية الشحن.",
    ),
    "deposits.status": (
        "Where the top-up stands: pending until the money is confirmed (by the gateway, or by staff for a bank "
        "transfer), completed once credited, failed when the payment failed or the transfer was rejected.",
        "وضع الشحن: قيد الانتظار حتى يتأكد وصول المال (من البوابة، أو من الموظفين للتحويل البنكي)، ومكتمل بعد "
        "الإضافة، وفشل إذا فشلت الدفعة أو رُفض التحويل.",
    ),
    "deposits.credited_at": (
        "When the amount was credited to the balance; blank until it is credited.",
        "وقت إضافة المبلغ إلى الرصيد؛ فارغ حتى تتم الإضافة.",
    ),

    # ------------------------------------------------------------------ withdrawals
    "withdrawals.ref": (
        "The withdrawal's reference (WD-…), the same one the client sees on their request and its notices.",
        "مرجع السحب (WD-…)، وهو نفسه الذي يراه العميل في طلبه وإشعاراته.",
        "The reference given when the withdrawal was requested; for a withdrawal without one, WD- followed by the "
        "first 12 characters of its unique identifier.",
        "المرجع المعطى للسحب عند طلبه؛ وللسحب الذي لا مرجع له: WD- متبوعة بأول 12 حرفاً من معرّفه الفريد.",
    ),
    "withdrawals.date": (
        "When the client requested the withdrawal; the amount left their available balance at that moment.",
        "وقت طلب العميل للسحب، وفيه خرج المبلغ من رصيده المتاح.",
    ),
    "withdrawals.party": (
        "E-mail of the client withdrawing the money.",
        "البريد الإلكتروني للعميل صاحب السحب.",
        "Read from the account that requested the withdrawal.",
        "يُقرأ من الحساب الذي طلب السحب.",
    ),
    "withdrawals.amount": (
        "The amount requested and taken from the client's wallet, in the record's own currency, shown in the "
        "Currency column; an instant payout's fee comes out of what is sent.",
        "المبلغ المطلوب والمخصوم من محفظة العميل، بعملة السجل نفسه الظاهرة في عمود العملة؛ وتُقتطع رسوم الصرف "
        "الفوري مما يُرسل.",
    ),
    "withdrawals.currency": (
        "Currency of the withdrawal amount; USD unless another currency is recorded.",
        "عملة مبلغ السحب؛ الدولار الأمريكي ما لم تُسجل عملة أخرى.",
    ),
    "withdrawals.method": (
        "How the money is paid out: bank transfer (including automatic payouts to the client's Stripe account) or "
        "crypto.",
        "طريقة صرف المال: تحويل بنكي (بما فيه الصرف التلقائي إلى حساب العميل في Stripe) أو عملات رقمية.",
    ),
    "withdrawals.bank": (
        "Bank of the client's registered account the withdrawal is paid to; blank for crypto, for payouts through "
        "Stripe, or when that account was deleted since.",
        "بنك الحساب المسجل للعميل الذي يُصرف إليه السحب؛ فارغ للعملات الرقمية، وللصرف عبر Stripe، أو إذا حُذف ذلك "
        "الحساب لاحقاً.",
        "Read from the registered bank account linked to the withdrawal, as it is now.",
        "يُقرأ من الحساب البنكي المسجل المرتبط بالسحب، كما هو الآن.",
    ),
    "withdrawals.speed": (
        "Payout speed: instant (to the client's debit card through Stripe, for a fee) or standard; every other "
        "withdrawal is standard.",
        "سرعة الصرف: فوري (إلى بطاقة الخصم الخاصة بالعميل عبر Stripe مقابل رسوم) أو عادي؛ وكل سحب آخر عادي.",
    ),
    "withdrawals.fee": (
        "Fee for an instant payout, in US dollars, taken out of what is sent; zero for a standard payout, or when "
        "an instant payout fell back to standard (the fee is then returned to the wallet).",
        "رسوم الصرف الفوري بالدولار الأمريكي، تُقتطع مما يُرسل؛ وصفر للصرف العادي، أو إذا تحوّل الصرف الفوري إلى "
        "عادي (فتُعاد الرسوم إلى المحفظة).",
    ),
    "withdrawals.status": (
        "Where the withdrawal stands: pending (requested), processing (being paid out), completed (paid out) or "
        "failed (not paid out; the amount was returned to the wallet).",
        "وضع السحب: قيد الانتظار (مطلوب)، قيد التنفيذ (جارٍ صرفه)، مكتمل (صُرف)، أو فشل (لم يُصرف وأُعيد المبلغ "
        "إلى المحفظة).",
    ),
    "withdrawals.processed": (
        "When the withdrawal was closed: paid out, or failed with the amount returned to the wallet; blank while "
        "pending or processing.",
        "وقت إغلاق السحب: بصرفه، أو بفشله وإعادة المبلغ إلى المحفظة؛ فارغ ما دام قيد الانتظار أو قيد التنفيذ.",
    ),
    "withdrawals.payout_ref": (
        "Reference of the payout recorded when it was paid: the bank or blockchain reference, or the Stripe "
        "transfer id for an automatic payout; blank until then or if none was recorded.",
        "مرجع الصرف المسجل عند صرفه: المرجع البنكي أو مرجع البلوكشين، أو معرّف التحويل في Stripe للصرف التلقائي؛ "
        "فارغ حتى ذلك الحين أو إذا لم يُسجل مرجع.",
    ),
    "withdrawals.failure": (
        "Why the payout did not happen (the amount is then returned to the wallet), or why an automatic payout is "
        "waiting; blank otherwise.",
        "سبب عدم الصرف (ويُعاد المبلغ حينها إلى المحفظة)، أو سبب انتظار صرف تلقائي؛ فارغ في غير ذلك.",
    ),

    # ------------------------------------------------------------------ client wallets
    "wallets.party": (
        "E-mail of the account that owns the wallet.",
        "البريد الإلكتروني للحساب المالك للمحفظة.",
        "Read from the owner's account.",
        "يُقرأ من حساب المالك.",
    ),
    "wallets.role": (
        "The owner's account type, such as investor, liquidity provider, owner, developer or broker.",
        "نوع حساب المالك، مثل مستثمر أو مزود سيولة أو مالك أو مطور أو وسيط.",
        "Read from the owner's profile.",
        "يُقرأ من الملف الشخصي للمالك.",
    ),
    "wallets.entries": (
        "Number of entries, credits and debits, ever written to the wallet.",
        "عدد القيود، الدائنة والمدينة، المسجلة في المحفظة منذ إنشائها.",
        "Count of the wallet's entries.",
        "عدد قيود المحفظة.",
    ),
    "wallets.credits": (
        "Total of all money credited to the wallet since it was opened, in US dollars.",
        "مجموع كل المبالغ المضافة إلى المحفظة منذ فتحها بالدولار الأمريكي.",
        "Sum of the amounts of the wallet's credit entries.",
        "مجموع مبالغ القيود الدائنة في المحفظة.",
    ),
    "wallets.debits": (
        "Total of all money taken out of the wallet since it was opened, in US dollars.",
        "مجموع كل المبالغ المخصومة من المحفظة منذ فتحها بالدولار الأمريكي.",
        "Sum of the amounts of the wallet's debit entries.",
        "مجموع مبالغ القيود المدينة في المحفظة.",
    ),
    "wallets.currency": (
        "Currency the wallet's balance is kept in; USD by default.",
        "العملة التي يُحتفظ بها رصيد المحفظة؛ الدولار الأمريكي افتراضياً.",
    ),
    "wallets.address": (
        "Address of the blockchain wallet the platform holds for the owner, where their units sit on the "
        "blockchain; blank if they have none yet.",
        "عنوان محفظة البلوكشين التي تحفظها المنصة للمالك، حيث توجد وحداته على البلوكشين؛ فارغ إذا لم تكن له محفظة "
        "بعد.",
        *_CHAIN_WALLET,
    ),
    "wallets.network": (
        "Blockchain network of the owner's wallet: BSC Testnet or BNB Smart Chain; blank if they have no blockchain "
        "wallet.",
        "شبكة البلوكشين لمحفظة المالك: شبكة BSC التجريبية أو شبكة BNB Smart Chain الرئيسية؛ فارغة إذا لم تكن له "
        "محفظة بلوكشين.",
        *_CHAIN_WALLET,
    ),

    # ------------------------------------------------------------------ wallet entries
    "wallet_entries.ref": _ref("ENT", "entry", "للقيد"),
    "wallet_entries.date": (
        "When the entry was written to the wallet.",
        "وقت تسجيل القيد في المحفظة.",
    ),
    "wallet_entries.party": (
        "E-mail of the account whose wallet the entry is in.",
        "البريد الإلكتروني للحساب الذي يقع القيد في محفظته.",
        *_WALLET_OWNER,
    ),
    "wallet_entries.type": (
        "Whether the entry added money to the wallet (credit) or took money out of it (debit).",
        "هل أضاف القيد مالاً إلى المحفظة (دائن) أم خصم منها (مدين).",
    ),
    "wallet_entries.source": (
        "The kind of operation that created the entry, in words, such as wallet top-up, withdrawal request, "
        "installment paid from the wallet, sale proceeds, distribution or refund.",
        "نوع العملية التي أنشأت القيد بالكلمات، مثل شحن المحفظة أو طلب سحب أو قسط مدفوع من المحفظة أو عائدات بيع أو "
        "توزيع أو استرداد.",
    ),
    "wallet_entries.amount": (
        "The entry's amount, always positive, in the record's own currency, shown in the Currency column; whether "
        "it adds or takes away is in Credit / debit.",
        "مبلغ القيد، موجب دائماً، بعملة السجل نفسه الظاهرة في عمود العملة؛ وكونه إضافة أو خصماً يظهر في عمود دائن / "
        "مدين.",
    ),
    "wallet_entries.signed": (
        "The amount with its direction, positive for a credit and negative for a debit, in the record's own "
        "currency, shown in the Currency column; its total is the net movement.",
        "المبلغ مع اتجاهه، موجب للدائن وسالب للمدين، بعملة السجل نفسه الظاهرة في عمود العملة؛ ومجموعه صافي الحركة.",
        "The amount as it is for a credit; the amount with a minus sign for a debit.",
        "المبلغ كما هو للقيد الدائن، والمبلغ بإشارة سالبة للقيد المدين.",
    ),
    "wallet_entries.currency": (
        "Currency of the entry: the wallet's currency, USD by default.",
        "عملة القيد: عملة المحفظة، والدولار الأمريكي افتراضياً.",
    ),
    "wallet_entries.balance_after": (
        "The wallet's available balance right after this entry, in the record's own currency, shown in the "
        "Currency column; for older entries it was recomputed from the entries in order.",
        "رصيد المحفظة المتاح بعد هذا القيد مباشرة، بعملة السجل نفسه الظاهرة في عمود العملة؛ وللقيود القديمة أُعيد "
        "حسابه من القيود بترتيبها.",
    ),
    "wallet_entries.linked": (
        "Reference of the operation that created the entry: the purchase, installment, payment, top-up, "
        "withdrawal, market deal, transfer, distribution or approval request; blank when it is linked to no "
        "record.",
        "مرجع العملية التي أنشأت القيد: عملية الشراء أو القسط أو الدفعة أو الشحن أو السحب أو صفقة السوق أو التحويل "
        "أو التوزيع أو طلب الاعتماد؛ فارغ إذا لم يرتبط القيد بأي سجل.",
        "The permanent reference of the record the entry points to, as shown on that record.",
        "المرجع الدائم للسجل الذي يشير إليه القيد، كما يظهر في ذلك السجل.",
    ),
    "wallet_entries.property": (
        "Name of the property the entry's operation concerned; blank for top-ups, withdrawals, adjustments and any "
        "other entry not about a property.",
        "اسم العقار الذي تخصه عملية القيد؛ فارغ لعمليات الشحن والسحب والتعديلات وكل قيد لا يخص عقاراً.",
        "Read from the record that created the entry: the purchase, the installment's plan, the payment's plan or "
        "purchase, the market deal, the transfer or the distribution.",
        "يُقرأ من السجل الذي أنشأ القيد: عملية الشراء، أو خطة القسط، أو خطة الدفعة أو عملية شرائها، أو صفقة السوق، أو "
        "التحويل، أو التوزيع.",
    ),
    "wallet_entries.memo": (
        "Free-text description written with the entry by the operation that created it; it can name people, so "
        "it is treated as personal data.",
        "وصف نصي حر كُتب مع القيد من العملية التي أنشأته؛ وقد يذكر أشخاصاً، لذا يُعامل كبيانات شخصية.",
    ),

    # ------------------------------------------------------------------ holdings
    "holdings.ref": _ref("HLD", "holding", "للحيازة"),
    "holdings.holder": (
        "E-mail of the account holding the units.",
        "البريد الإلكتروني للحساب الحائز للوحدات.",
        "Read from the owner of the wallet the units are held in.",
        "يُقرأ من مالك المحفظة التي تُحفظ فيها الوحدات.",
    ),
    "holdings.holder_role": (
        "The holder's account type, such as investor, or liquidity provider for units bought on the liquidity "
        "market.",
        "نوع حساب الحائز، مثل مستثمر، أو مزود سيولة للوحدات التي اشتراها من سوق السيولة.",
        "Read from the holder's profile.",
        "يُقرأ من الملف الشخصي للحائز.",
    ),
    "holdings.property": (
        "Name of the property, as recorded on the holding.",
        "اسم العقار كما سُجل في الحيازة.",
    ),
    "holdings.units": (
        "Units of the property in this holding now, locked units included.",
        "وحدات العقار في هذه الحيازة الآن، بما فيها الوحدات المقفلة.",
    ),
    "holdings.locked": (
        "Units that cannot be sold or moved for now: listed on a market, not yet paid under an installment plan, "
        "pledged to Nova Finance after a Nova Sukuk purchase, or set aside for a gift or transfer not yet "
        "delivered.",
        "وحدات لا يمكن بيعها أو نقلها حالياً: معروضة في سوق، أو لم تُسدد بعد ضمن خطة تقسيط، أو مرهونة لصالح Nova "
        "Finance بعد شرائها بصكوك Nova، أو محجوزة لهدية أو تحويل لم يُسلَّم بعد.",
    ),
    "holdings.developer": _DEVELOPER,
    "holdings.pct": (
        "The holding's share of the property's total units, in percent (units ÷ total units × 100).",
        "حصة الحيازة من إجمالي وحدات العقار بالنسبة المئوية (الوحدات ÷ إجمالي الوحدات × 100).",
    ),
    "holdings.distributions": (
        "Rental income distributed to this holding so far, in US dollars.",
        "دخل الإيجار الموزع على هذه الحيازة حتى الآن بالدولار الأمريكي.",
    ),
    "holdings.acquired": (
        "When the account first received units of the property; later purchases add to the same holding and keep "
        "this date.",
        "وقت حصول الحساب على وحدات العقار لأول مرة؛ والمشتريات اللاحقة تُضاف إلى الحيازة نفسها وتُبقي هذا التاريخ.",
    ),
    "holdings.status": (
        "Active while the account holds units of the property; sold once none are left.",
        "نشط ما دام الحساب يملك وحدات من العقار؛ ومباع حين لا يبقى منها شيء.",
    ),
    "holdings.wallet": (
        "Address of the blockchain wallet the holding belongs to.",
        "عنوان محفظة البلوكشين التي تنتمي إليها الحيازة.",
        "Read from the holder's blockchain wallet.",
        "يُقرأ من محفظة البلوكشين الخاصة بالحائز.",
    ),

    # ------------------------------------------------------------------ blockchain transactions
    "chain_txs.date": (
        "When the platform recorded the movement, once the blockchain had confirmed it.",
        "وقت تسجيل المنصة للحركة بعد أن أكدها البلوكشين.",
    ),
    "chain_txs.hash": (
        "The transaction's identifier on the blockchain; it opens the transaction in the network's explorer.",
        "معرّف المعاملة على البلوكشين؛ ويفتح المعاملة في مستكشف الشبكة.",
    ),
    "chain_txs.type": (
        "What the movement did: Issue (units issued to a wallet) or Transfer (units moved between wallets).",
        "ما قامت به الحركة: إصدار (وحدات صدرت إلى محفظة) أو نقل (وحدات انتقلت بين محفظتين).",
    ),
    "chain_txs.direction": (
        "Whether the units came into this wallet (received) or left it (sent); a transfer has one row for each "
        "side.",
        "هل دخلت الوحدات هذه المحفظة (وارد) أم خرجت منها (صادر)؛ وللنقل صف لكل طرف.",
    ),
    "chain_txs.wallet": (
        "Address of the platform-held wallet this row is about.",
        "عنوان المحفظة التي تحفظها المنصة ويخصها هذا الصف.",
        "Read from the wallet the movement was recorded for.",
        "يُقرأ من المحفظة التي سُجلت لها الحركة.",
    ),
    "chain_txs.party": (
        "E-mail of the account that owns the wallet.",
        "البريد الإلكتروني للحساب المالك للمحفظة.",
        *_WALLET_OWNER,
    ),
    "chain_txs.counterparty": (
        "Address of the wallet on the other side of a transfer; blank for a mint.",
        "عنوان المحفظة في الطرف الآخر من النقل؛ فارغ في الإصدار.",
    ),
    "chain_txs.property": (
        "The property the units belong to, by its name (its short identifier when no property has it).",
        "العقار الذي تنتمي إليه الوحدات، باسمه (وبمعرّفه المختصر إن لم يعد هناك عقار به).",
    ),
    "chain_txs.symbol": (
        "Symbol of the property's units on the blockchain.",
        "رمز وحدات العقار على البلوكشين.",
    ),
    "chain_txs.units": (
        "Number of units the movement carried.",
        "عدد الوحدات التي حملتها الحركة.",
    ),
    "chain_txs.amount": (
        "Value of the movement in US dollars: a purchase's value for its mint, the cash paid in a market deal, the "
        "value recorded for a gift or transfer, or units × unit price for a mint syncing the blockchain to the "
        "record; blank if none was recorded.",
        "قيمة الحركة بالدولار الأمريكي: قيمة الشراء لإصدار عملية شراء، والنقد المدفوع في صفقة السوق، والقيمة المسجلة "
        "لهدية أو تحويل، أو الوحدات × سعر الوحدة لإصدار يطابق البلوكشين مع السجل؛ فارغة إذا لم تُسجل قيمة.",
    ),
    "chain_txs.linked": (
        "Reference of the record the movement belongs to: the purchase, market deal, transfer or holding; blank "
        "when it could not be matched to exactly one record.",
        "مرجع السجل الذي تتبعه الحركة: عملية الشراء أو صفقة السوق أو التحويل أو الحيازة؛ فارغ إذا تعذّر ربطها بسجل "
        "واحد بعينه.",
        "The permanent reference of the linked record, as shown on that record.",
        "المرجع الدائم للسجل المرتبط، كما يظهر في ذلك السجل.",
    ),
    "chain_txs.contract": (
        "Address of the property's token contract the movement ran on; blank when it was not recorded.",
        "عنوان العقد الذكي لوحدات العقار الذي جرت عليه الحركة؛ فارغ إذا لم يُسجل.",
    ),
    "chain_txs.status": (
        "Status of the movement as recorded: confirmed, since the platform records a movement only after the "
        "blockchain's receipt.",
        "حالة الحركة كما سُجلت: مؤكد، لأن المنصة لا تسجل الحركة إلا بعد إيصال البلوكشين.",
    ),
    "chain_txs.block": (
        "Number of the blockchain block that included the transaction.",
        "رقم كتلة البلوكشين التي تضمنت المعاملة.",
    ),
    "chain_txs.chain": (
        "Identifier of the blockchain network: 97 for BSC Testnet, 56 for BNB Smart Chain.",
        "معرّف شبكة البلوكشين: 97 لشبكة BSC التجريبية، و56 لشبكة BNB Smart Chain.",
    ),

    # ------------------------------------------------------------------ registered bank accounts
    "bank_accounts.party": (
        "E-mail of the client who registered the bank account.",
        "البريد الإلكتروني للعميل الذي سجل الحساب البنكي.",
        "Read from the client's account.",
        "يُقرأ من حساب العميل.",
    ),
    "bank_accounts.holder": (
        "Name of the account holder, as the client entered it.",
        "اسم صاحب الحساب كما أدخله العميل.",
    ),
    "bank_accounts.bank": (
        "Name of the bank, as the client entered it.",
        "اسم البنك كما أدخله العميل.",
    ),
    "bank_accounts.number": (
        "The account number with all but its last 4 characters hidden.",
        "رقم الحساب مع إخفاء كل خاناته عدا آخر 4.",
    ),
    "bank_accounts.iban": (
        "The IBAN with all but its first 4 and last 4 characters hidden; blank when none was given.",
        "رقم الآيبان مع إخفاء كل خاناته عدا أول 4 وآخر 4؛ فارغ إذا لم يُدخل.",
    ),
    "bank_accounts.swift": (
        "The bank's SWIFT (BIC) code, as entered; blank when none was given.",
        "رمز سويفت للبنك كما أُدخل؛ فارغ إذا لم يُدخل.",
    ),
    "bank_accounts.country": (
        "Country of the bank account, as the client entered it.",
        "دولة الحساب البنكي كما أدخلها العميل.",
    ),
    "bank_accounts.currency": (
        "Currency of the bank account, as the client entered it.",
        "عملة الحساب البنكي كما أدخلها العميل.",
    ),
    "bank_accounts.verified": (
        "Whether the bank account is marked as verified. No step on the platform marks an account verified yet, "
        "so every account reads No until such a check is added — it is not a failed verification.",
        "هل الحساب البنكي مُعلَّم كموثق. لا توجد بعد خطوة في المنصة توثّق الحساب، لذا تظهر كل الحسابات «لا» حتى "
        "تُضاف هذه الخطوة — وهذا لا يعني أن التوثيق فشل.",
    ),
    "bank_accounts.default": (
        "Yes for the account the client chose as their default for withdrawals.",
        "نعم للحساب الذي اختاره العميل افتراضياً للسحوبات.",
    ),
    "bank_accounts.used": (
        "Number of withdrawals made to this account, whatever their status.",
        "عدد السحوبات المطلوبة إلى هذا الحساب، أياً كانت حالتها.",
        "Count of the withdrawals linked to the account.",
        "عدد السحوبات المرتبطة بالحساب.",
    ),

    # ------------------------------------------------------------------ blockchain wallets
    "chain_wallets.party": (
        "E-mail of the account the wallet belongs to.",
        "البريد الإلكتروني للحساب الذي تخصه المحفظة.",
        "Read from the wallet's owner.",
        "يُقرأ من مالك المحفظة.",
    ),
    "chain_wallets.address": (
        "The wallet's public address on the blockchain.",
        "العنوان العام للمحفظة على البلوكشين.",
    ),
    "chain_wallets.network": (
        "The blockchain network the wallet is on: BSC Testnet or BNB Smart Chain.",
        "شبكة البلوكشين التي تعمل عليها المحفظة: شبكة BSC التجريبية أو شبكة BNB Smart Chain الرئيسية.",
    ),
    "chain_wallets.type": (
        "How the wallet is held: custodial, meaning the platform keeps its key on the client's behalf.",
        "طريقة حفظ المحفظة: تحفظها المنصة، أي أن المنصة تحتفظ بمفتاحها نيابة عن العميل.",
    ),
    "chain_wallets.holdings": (
        "Number of properties the wallet holds units of now, per the platform's records.",
        "عدد العقارات التي تملك المحفظة وحدات فيها الآن وفق سجلات المنصة.",
        "Count of the wallet's active holdings with more than zero units.",
        "عدد حيازات المحفظة النشطة التي فيها أكثر من صفر وحدة.",
    ),
    "chain_wallets.units": (
        "Total units the wallet holds now across all properties, per the platform's records, locked units "
        "included.",
        "إجمالي الوحدات التي تملكها المحفظة الآن في كل العقارات وفق سجلات المنصة، بما فيها المقفلة.",
        "Sum of the units in the wallet's active holdings.",
        "مجموع الوحدات في حيازات المحفظة النشطة.",
    ),
    "chain_wallets.txs": (
        "Number of blockchain transactions recorded for the wallet (mints and transfers, both directions); "
        "settlements made only in the platform's records are not counted.",
        "عدد معاملات البلوكشين المسجلة للمحفظة (إصدار ونقل، في الاتجاهين)؛ ولا تُحسب التسويات التي تمت في سجلات "
        "المنصة فقط.",
        "Count of the wallet's recorded transactions, excluding those marked as settled off the blockchain.",
        "عدد المعاملات المسجلة للمحفظة، دون المعلَّمة كتسويات خارج البلوكشين.",
    ),
    "chain_wallets.created": (
        "When the wallet was created for the account.",
        "وقت إنشاء المحفظة للحساب.",
    ),

    # ------------------------------------------------------------------ units: record vs blockchain
    "chain_reads.party": (
        "E-mail of the account that owns the wallet that was read.",
        "البريد الإلكتروني للحساب المالك للمحفظة التي جرت قراءتها.",
        *_WALLET_OWNER,
    ),
    "chain_reads.wallet": (
        "Address of the client's blockchain wallet that was read.",
        "عنوان محفظة البلوكشين للعميل التي جرت قراءتها.",
        "Read from the wallet record.",
        "يُقرأ من سجل المحفظة.",
    ),
    "chain_reads.property": (
        "Name of the property whose contract was read.",
        "اسم العقار الذي قُرئ عقده.",
        "The name of the property with the short identifier stored on the reading.",
        "اسم العقار صاحب المعرّف المختصر المسجل في القراءة.",
    ),
    "chain_reads.record": (
        "Units of the property in the wallet's holding in the platform's record at the time of the reading; 0 "
        "when the record shows none.",
        "وحدات العقار في حيازة المحفظة في سجل المنصة وقت القراءة؛ و0 إذا لم يظهر في السجل شيء.",
    ),
    "chain_reads.free": (
        "Of the units in the record, those not locked; listed units may sit in escrow outside the wallet.",
        "من الوحدات في السجل، غير المقفلة منها؛ فالوحدات المعروضة قد تكون محجوزة في الضمان خارج المحفظة.",
    ),
    "chain_reads.onchain": (
        "Units the property's contract showed in the wallet at the last successful reading.",
        "الوحدات التي أظهرها عقد العقار في المحفظة عند آخر قراءة ناجحة.",
    ),
    "chain_reads.difference": (
        "Units on the blockchain minus units in the record: positive when the blockchain shows more, negative when "
        "it shows fewer; a listed holding can show a difference and still match.",
        "الوحدات على البلوكشين ناقص الوحدات في السجل: موجب إذا أظهر البلوكشين أكثر، وسالب إذا أظهر أقل؛ وقد يظهر فرق "
        "لحيازة معروضة وتبقى مطابقة.",
        "Units on the blockchain minus units in the record.",
        "الوحدات على البلوكشين ناقص الوحدات في السجل.",
    ),
    "chain_reads.matches": (
        "Yes when the blockchain shows either all the units in the record or only the unlocked ones (listed units "
        "may sit in escrow); no otherwise.",
        "نعم إذا أظهر البلوكشين كل الوحدات في السجل أو غير المقفلة منها فقط (فالوحدات المعروضة قد تكون في الضمان)؛ "
        "ولا في غير ذلك.",
    ),
    "chain_reads.contract": (
        "Address of the property's token contract that was read.",
        "عنوان العقد الذكي لوحدات العقار الذي جرت قراءته.",
    ),
    "chain_reads.read_at": (
        "When the last successful check read this wallet; a check that could not reach the blockchain keeps the "
        "earlier reading.",
        "وقت آخر فحص ناجح قرأ هذه المحفظة؛ والفحص الذي تعذّر عليه الوصول إلى البلوكشين يُبقي القراءة السابقة.",
    ),
}
