"""Dictionary text for the datasets in datasets/parties.py (M14-C1)."""
from __future__ import annotations


def _ref(prefix: str, en: str, ar_for: str) -> tuple:
    """A record's stable reference: what it is and how it is formed (apps/control/refs.py)."""
    return (
        f"The {en}'s permanent reference ({prefix}-…), the same on every screen, report and file; it never changes.",
        f"المرجع الدائم {ar_for} ({prefix}-…)، وهو نفسه في كل الشاشات والتقارير والملفات ولا يتغير.",
        f"{prefix}- followed by the first 12 characters of the record's internal identifier (without dashes), "
        "in capitals.",
        f"البادئة {prefix}- يليها أول 12 حرفاً من المعرّف الداخلي للسجل (بدون الشرطات) بالأحرف الكبيرة.",
    )


def _business_party(ds: str, en: str, ar: str, ar_for: str, prefix: str, *, directory: bool = False,
                    owner: bool = False, contact_company: bool = False) -> dict:
    """The columns every business party shares: reference, company, contact, approval, business
    verification and dates. `ar` is the party in Arabic as it follows a noun ("المطور"), `ar_for`
    with the preposition ("للمطور"). `directory`: the partner's company and country are also the
    fields it fills in for the public partners directory.

    How the record comes about (apps/roles/services.py): the owner role is taken at once
    (`owner`, become_owner); the other roles are granted when an admin approves a role application
    (_grant: approved now, business verification marked approved, contact e-mail = the account's,
    contact name = the company name for a developer or partner — `contact_company`). A party may
    also have applied through the earlier verification pages, approved with its business
    verification (mark_approved)."""
    if directory:
        company = (f"The {en}'s company name, from its role application or as entered for the public partners "
                   "directory; blank when not given.",
                   f"اسم شركة {ar} من طلب الدور أو كما أُدخل لدليل الشركاء العام، ويكون فارغاً إذا لم يُذكر.")
        country = (f"The {en}'s country, from its role application or as entered for the public partners directory; "
                   "blank when not given.",
                   f"دولة {ar} من طلب الدور أو كما أُدخلت لدليل الشركاء العام، وتكون فارغة إذا لم تُذكر.")
    else:
        company = (f"The {en}'s company name as given in its application; blank when not given.",
                   f"اسم شركة {ar} كما ورد في طلبه، ويكون فارغاً إذا لم يُذكر.")
        country = (f"The country given in the {en}'s application; blank when not given.",
                   f"الدولة كما وردت في طلب {ar}، وتكون فارغة إذا لم تُذكر.")
    states_en = f"Whether the {en} is approved on the platform: pending, approved, rejected or suspended."
    states_ar = f"هل {ar} معتمد على المنصة: قيد الانتظار أو معتمد أو مرفوض أو موقوف."
    kyb_en = (f"Where the {en}'s business verification stands: not started, documents pending (a first document "
              "uploaded), under review, approved or rejected")
    kyb_ar = (f"مرحلة التحقق من منشأة {ar}: لم يبدأ، أو مستندات ناقصة (رُفع أول مستند)، أو قيد المراجعة، أو معتمد، "
              "أو مرفوض")
    if owner:
        status = (f"{states_en} An account that takes the owner role is approved at once; one that applied through "
                  "the verification pages is approved when its business verification is.",
                  f"{states_ar} والحساب الذي يتخذ دور المالك يُعتمد فوراً، أما من قدّم طلبه عبر صفحات التحقق فيُعتمد "
                  "عند اعتماد التحقق من منشأته.")
        contact = ("The name of the owner's contact person as given in its application; for a record created when the "
                   "account took the owner role, the account's full name (its e-mail when no name is set).",
                   "اسم الشخص المسؤول عن التواصل لدى المالك كما ورد في طلبه؛ وللسجل الذي أُنشئ عند اتخاذ الحساب دور "
                   "المالك: الاسم الكامل للحساب (أو بريده الإلكتروني إذا لم يُحدَّد اسم).")
        email = ("The contact e-mail given in the owner's application; the account's sign-in e-mail for a record "
                 "created when the account took the owner role.",
                 "البريد الإلكتروني للتواصل كما ورد في طلب المالك؛ والبريد الذي يدخل به الحساب للسجل الذي أُنشئ عند "
                 "اتخاذه دور المالك.")
        phone = ("The contact phone number given in the owner's application, or the phone in the account profile for a "
                 "record created when the account took the owner role; blank when not given.",
                 "رقم هاتف التواصل كما ورد في طلب المالك، أو رقم الهاتف في ملف الحساب للسجل الذي أُنشئ عند اتخاذه دور "
                 "المالك؛ ويكون فارغاً إذا لم يُذكر.")
        kyb = (f"{kyb_en}; taking the owner role does not change it, so an approved owner may show not started.",
               f"{kyb_ar}؛ واتخاذ دور المالك لا يغيّر هذه المرحلة، لذا قد يظهر مالك معتمد بحالة «لم يبدأ».")
        applied = ("When the owner's record was created: when it applied through the verification pages, or when the "
                   "account took the owner role.",
                   "تاريخ ووقت إنشاء سجل المالك: عند تقديم طلبه عبر صفحات التحقق، أو عند اتخاذ الحساب دور المالك.")
        approved = ("When the owner was first approved; blank when it has never been approved.",
                    f"تاريخ ووقت أول اعتماد {ar_for}، ويكون فارغاً إذا لم يُعتمد قط.")
    else:
        status = (f"{states_en} An admin approves it from its role application, or it is approved when its business "
                  "verification is" + ("; a listing in the public directory is approved separately." if directory
                                       else "."),
                  f"{states_ar} يعتمده أحد المسؤولين من طلب الدور، أو يُعتمد عند اعتماد التحقق من منشأته"
                  + ("، أما ظهوره في الدليل العام فيُعتمد بشكل منفصل." if directory else "."))
        if contact_company:
            contact = (f"The name of the {en}'s contact person as given in its application; the company name when the "
                       "record was created from a role application.",
                       f"اسم الشخص المسؤول عن التواصل لدى {ar} كما ورد في طلبه؛ واسم الشركة إذا أُنشئ السجل من طلب دور.")
        else:
            contact = (f"The name of the {en}'s contact person, as given in its application.",
                       f"اسم الشخص المسؤول عن التواصل لدى {ar} كما ورد في طلبه.")
        email = (f"The contact e-mail given in the {en}'s application; the account's sign-in e-mail when the record "
                 "was created from a role application.",
                 f"البريد الإلكتروني للتواصل كما ورد في طلب {ar}؛ والبريد الذي يدخل به الحساب إذا أُنشئ السجل من طلب "
                 "دور.")
        phone = (f"The contact phone number given in the {en}'s application; blank when not given.",
                 f"رقم هاتف التواصل كما ورد في طلب {ar}، ويكون فارغاً إذا لم يُذكر.")
        kyb = (f"{kyb_en}; approving its role application marks it approved too.",
               f"{kyb_ar}؛ وعند اعتماد طلب الدور يُعتمد التحقق أيضاً.")
        applied = (f"When the {en}'s record was created: when it applied through the verification pages, or when an "
                   "admin approved its role application.",
                   f"تاريخ ووقت إنشاء سجل {ar}: عند تقديم طلبه عبر صفحات التحقق، أو عند اعتماد أحد المسؤولين طلب "
                   "الدور الخاص به.")
        approved = (f"When the {en} was approved (a later approval of a role application replaces the date); blank "
                    "when it has never been approved.",
                    f"تاريخ ووقت اعتماد {ar} (واعتماد لاحق لطلب دور يستبدل هذا التاريخ)، ويكون فارغاً إذا لم يُعتمد "
                    "قط.")
    return {
        f"{ds}.ref": _ref(prefix, en, ar_for),
        f"{ds}.company": company,
        f"{ds}.contact": contact,
        f"{ds}.email": email,
        f"{ds}.phone": phone,
        f"{ds}.country": country,
        f"{ds}.status": status,
        f"{ds}.kyb": kyb,
        f"{ds}.applied": applied,
        f"{ds}.approved": approved,
    }


_JOINT_EN = " A co-owned property counts in full for each owner."
_JOINT_AR = " والعقار المملوك لأكثر من مالك يُحسب كاملاً لكل مالك."


def _party_money(ds: str, en: str, ar_account: str, *, joint: bool = False) -> dict:
    """What a developer / owner collected on its properties' sales, withdrew, and holds now.
    `ar_account` is its account in Arabic ("حساب المطور"); `joint`: a property can have several owners."""
    j_en, j_ar = (_JOINT_EN, _JOINT_AR) if joint else ("", "")
    return {
        f"{ds}.collected_upfront": (
            "US dollars collected at purchase on units sold from its properties' offerings: a cash purchase's full "
            "value or an installment purchase's down payment. Fees, resales and test accounts excluded." + j_en,
            "المبلغ المحصل عند الشراء بالدولار الأمريكي على الوحدات المباعة من طرح عقاراته: كامل القيمة في الشراء "
            "النقدي أو الدفعة المقدمة في الشراء بالتقسيط، دون الرسوم وإعادة البيع وحسابات الاختبار." + j_ar,
            "Sum, over completed purchases from the offering of its non-test properties by non-test buyers, of the "
            "down payment for an installment purchase and the unit value otherwise.",
            "مجموع الدفعة المقدمة لكل شراء بالتقسيط وقيمة الوحدات لكل شراء آخر، على عمليات الشراء المكتملة من طرح "
            "عقاراته غير التجريبية من مشترين غير تجريبيين.",
        ),
        f"{ds}.collected_installments": (
            "US dollars paid so far as installments on installment plans for its properties; installment fees "
            "excluded, test accounts and test properties left out." + j_en,
            "المبالغ المسددة حتى الآن كأقساط على خطط التقسيط لعقاراته، بالدولار الأمريكي؛ دون رسوم التقسيط وحسابات "
            "الاختبار والعقارات التجريبية." + j_ar,
            "Sum of the amounts of the paid installments of plans for its non-test properties held by non-test "
            "investors.",
            "مجموع مبالغ الأقساط المسددة في خطط عقاراته غير التجريبية التي يحملها مستثمرون غير تجريبيين.",
        ),
        f"{ds}.paid_out": (
            f"Money that left the wallet of the {en}'s account through completed withdrawals, in US dollars, whatever "
            "the money came from; withdrawals still pending, being processed or failed are not counted.",
            f"الأموال التي خرجت من محفظة {ar_account} عبر عمليات سحب مكتملة، بالدولار الأمريكي، أياً كان مصدرها؛ ولا "
            "تُحتسب طلبات السحب المعلقة أو قيد التنفيذ أو الفاشلة.",
            "Sum of the amounts of the account's completed withdrawals.",
            "مجموع مبالغ عمليات السحب المكتملة للحساب.",
        ),
        f"{ds}.wallet_balance": (
            f"Money available in the wallet of the {en}'s account now, in US dollars; $0.00 when it has no wallet "
            "balance yet. Withdrawals requested and not yet paid are no longer in it.",
            f"الأموال المتاحة الآن في محفظة {ar_account}، بالدولار الأمريكي، و0.00 دولار إذا لم يكن له رصيد بعد. "
            "ولا تشمل طلبات السحب المقدَّمة التي لم تُصرف.",
            "The account's available wallet balance; $0.00 when it has no balance record.",
            "الرصيد المتاح في محفظة الحساب؛ و0.00 دولار إذا لم يكن له سجل رصيد.",
        ),
    }


DATASETS = {
    "developers": (
        "One row per developer account (a company developing properties listed on the platform): contact details, "
        "approval and business verification, its projects and properties, units offered and sold, money collected "
        "on its sales, withdrawals and wallet balance.",
        "صف لكل حساب مطور (شركة تطوّر عقارات مدرجة في المنصة): بيانات الاتصال، والاعتماد والتحقق من المنشأة، "
        "ومشاريعه وعقاراته، والوحدات المطروحة والمباعة، والأموال المحصلة من مبيعاته، والمسحوب ورصيد المحفظة.",
    ),
    "owners": (
        "One row per property owner account: contact details, approval and business verification, the properties "
        "linked to it, units offered and sold, money collected on their sales, withdrawals and wallet balance. A "
        "property with several owners counts in full for each.",
        "صف لكل حساب مالك عقار: بيانات الاتصال، والاعتماد والتحقق من المنشأة، والعقارات المرتبطة به، والوحدات "
        "المطروحة والمباعة، والأموال المحصلة من مبيعاتها، والمسحوب ورصيد المحفظة. والعقار الذي له أكثر من مالك "
        "يُحسب كاملاً لكل منهم.",
    ),
    "lps": (
        "One row per liquidity provider (a company that buys units from holders who want to exit): contact, business "
        "and payout details, approval and business verification, its balance, the units it bought and holds, its "
        "earnings, deposits and withdrawals.",
        "صف لكل مزود سيولة (جهة تشتري الوحدات من حائزيها الراغبين في الخروج): بيانات الاتصال والنشاط والحساب الذي "
        "تُصرف إليه أمواله، والاعتماد والتحقق من المنشأة، ورصيده، والوحدات التي اشتراها ويملكها، وأرباحه "
        "وإيداعاته وسحوباته.",
    ),
    "partners": (
        "One row per partner account (a service provider such as a valuer, property manager or insurer; partners do "
        "not earn on the platform): contact details, approval and business verification status, and application "
        "dates.",
        "صف لكل حساب شريك (مقدم خدمة مثل التقييم أو إدارة العقارات أو التأمين، ولا يحقق الشركاء أرباحاً على "
        "المنصة): بيانات الاتصال، وحالة الاعتماد والتحقق من المنشأة، وتواريخ الطلب.",
    ),
    "brokers": (
        "One row per broker (an agent who refers investors and properties for a commission): contact details, "
        "approval, referral code, commission rate, licence, the investors and properties referred, and commissions "
        "at each stage.",
        "صف لكل وسيط (وكيل يحيل المستثمرين والعقارات مقابل عمولة): بيانات الاتصال، والاعتماد، وكود الإحالة، ونسبة "
        "العمولة، والترخيص، والمستثمرون والعقارات المحالة، والعمولات في كل مرحلة.",
    ),
}


FIELDS = {
    # ------------------------------------------------------------------ investors
    "investors.ref": _ref("USR", "investor", "للمستثمر"),
    "investors.name": (
        "The investor's full name as held in the account profile; blank when not given.",
        "الاسم الكامل للمستثمر كما هو محفوظ في ملف الحساب، ويكون فارغاً إذا لم يُذكر.",
    ),
    "investors.email": (
        "The e-mail address the investor registered and signs in with.",
        "البريد الإلكتروني الذي سجّل به المستثمر ويدخل به إلى حسابه.",
    ),
    "investors.phone": (
        "The phone number in the investor's account profile; blank when not given.",
        "رقم الهاتف في ملف حساب المستثمر، ويكون فارغاً إذا لم يُذكر.",
    ),
    "investors.residence": (
        "The country the investor lives in; blank when it has not been given.",
        "الدولة التي يقيم فيها المستثمر، وتكون فارغة إذا لم تُذكر.",
        "The country given in the identity verification form; when that is empty, the country in the account "
        "settings.",
        "الدولة المذكورة في نموذج التحقق من الهوية؛ وإن كانت فارغة فالدولة المذكورة في إعدادات الحساب.",
    ),
    "investors.nationality": (
        "The nationality the investor gave in the identity verification form; blank when not given.",
        "الجنسية التي ذكرها المستثمر في نموذج التحقق من الهوية، وتكون فارغة إذا لم تُذكر.",
    ),
    "investors.joined": (
        "When the investor's account was registered.",
        "تاريخ ووقت تسجيل حساب المستثمر.",
    ),
    "investors.role": (
        "The account's current role: the one chosen at registration or the one last switched to among the roles it "
        "holds (investor, developer, owner, broker, liquidity provider, partner or admin). Accounts in another role "
        "are listed once they acquire units.",
        "الدور الحالي للحساب: الدور الذي اختير عند التسجيل، أو آخر دور انتقل إليه من بين الأدوار التي يملكها (مستثمر "
        "أو مطور أو مالك أو وسيط أو مزود سيولة أو شريك أو إدارة). وتظهر حسابات الأدوار الأخرى في هذه القائمة متى "
        "حصلت على وحدات.",
    ),
    "investors.account_status": (
        "Active, or Inactive when the account has been deactivated or deleted, or once an inheritance claim on it is "
        "approved; an inactive account cannot sign in.",
        "نشط، أو غير نشط إذا أُوقف الحساب أو حُذف، أو بعد اعتماد مطالبة ميراث عليه؛ ولا يمكن الدخول إلى حساب غير نشط.",
    ),
    "investors.kyc": (
        "Where the investor's identity verification stands: not started (no verification record), pending (nothing "
        "submitted yet), submitted (awaiting review), approved or rejected.",
        "حالة التحقق من هوية المستثمر: لم يبدأ (لا يوجد سجل تحقق)، أو قيد الانتظار (لم يُقدَّم شيء بعد)، أو مقدم "
        "(بانتظار المراجعة)، أو معتمد، أو مرفوض.",
        "The status of the investor's verification record; Not started when there is no such record.",
        "حالة سجل التحقق الخاص بالمستثمر؛ و«لم يبدأ» إذا لم يوجد له سجل.",
    ),
    "investors.kyc_approved": (
        "When the investor's identity verification was approved; blank when it has never been approved.",
        "تاريخ ووقت اعتماد التحقق من هوية المستثمر، ويكون فارغاً إذا لم يُعتمد قط.",
    ),
    "investors.broker": (
        "The broker, by name, whose referral link or code the investor registered through; set once at registration "
        "and never changed. Blank when the investor registered directly.",
        "الوسيط (باسمه) الذي سجّل المستثمر عبر رابط الإحالة أو الكود الخاص به؛ يُحدد مرة واحدة عند التسجيل ولا "
        "يتغير، ويكون فارغاً إذا سجّل المستثمر مباشرة.",
    ),
    "investors.source": (
        "How the investor came to register: the referral code of the referring broker, or Direct (no referral).",
        "كيف وصل المستثمر إلى التسجيل: كود الإحالة الخاص بالوسيط المحيل، أو «مباشر (بدون إحالة)».",
        "The referral code of the broker linked to the investor at registration; Direct when there is none.",
        "كود الإحالة للوسيط المرتبط بالمستثمر عند التسجيل؛ و«مباشر» إذا لم يوجد.",
    ),
    "investors.purchases": (
        "The number of completed purchases the investor made from property offerings; 0 when none.",
        "عدد عمليات الشراء المكتملة التي أجراها المستثمر من طروحات العقارات، وصفر إذا لم توجد.",
        "Count of the investor's completed purchases, leaving out units bought on the secondary or liquidity market, "
        "received as a gift, family transfer or inheritance, or taken over as part of an installment plan.",
        "عدد عمليات الشراء المكتملة للمستثمر، دون الوحدات المشتراة من السوق الثانوي أو سوق السيولة، أو المستلمة "
        "هدية أو تحويلاً عائلياً أو ميراثاً، أو المنتقلة إليه كجزء من خطة تقسيط.",
    ),
    "investors.invested_property_names": (
        "The names of the properties in which the investor has a completed purchase by any channel, held now or not; "
        "an Arabic reader sees their Arabic names. Blank when none.",
        "أسماء العقارات التي للمستثمر فيها عملية شراء مكتملة بأي طريقة، سواء ما زال يملك فيها أم لا؛ ويراها "
        "القارئ العربي بأسمائها العربية. ويكون فارغاً إذا لم توجد.",
        "One name per property with a completed purchase record of the investor: from an offering, the secondary or "
        "liquidity market, a plan sale, a gift, a family transfer or an inheritance.",
        "اسم واحد لكل عقار للمستثمر فيه سجل شراء مكتمل: من طرح أو من السوق الثانوي أو سوق السيولة أو بيع خطة أو "
        "هدية أو تحويل عائلي أو ميراث.",
    ),
    "investors.units": (
        "The units the investor holds now across all properties, including units locked for a listing, a pending "
        "transfer or an installment plan not yet paid in full.",
        "الوحدات التي يملكها المستثمر الآن في كل العقارات، بما فيها الوحدات المحجوزة لعرض بيع أو تحويل قيد "
        "التنفيذ أو خطة تقسيط لم تُسدد بالكامل.",
        "Sum of the units in the investor's active holdings.",
        "مجموع الوحدات في حيازات المستثمر النشطة.",
    ),
    "investors.balance": (
        "Money available in the investor's platform wallet now, in US dollars; $0.00 when the account has no wallet "
        "balance yet. Withdrawals already requested are no longer in it.",
        "الأموال المتاحة الآن في محفظة المستثمر على المنصة، بالدولار الأمريكي، و0.00 دولار إذا لم يكن للحساب رصيد "
        "بعد. ولا تشمل طلبات السحب المقدَّمة.",
        "The wallet's available balance; $0.00 when the account has no wallet balance record.",
        "الرصيد المتاح في المحفظة؛ و0.00 دولار إذا لم يكن للحساب سجل رصيد.",
    ),
    "investors.reserved": (
        "Money set aside for withdrawals the investor has requested that are not paid out yet, in US dollars; it has "
        "already left the available balance. $0.00 when none.",
        "الأموال المحجوزة لطلبات سحب قدّمها المستثمر ولم تُصرف بعد، بالدولار الأمريكي؛ وقد خرجت بالفعل من الرصيد "
        "المتاح. و0.00 دولار إذا لم توجد.",
        "The wallet's amount reserved for withdrawals; $0.00 when the account has no wallet balance record.",
        "المبلغ المحجوز للسحب في المحفظة؛ و0.00 دولار إذا لم يكن للحساب سجل رصيد.",
    ),
    "investors.last_login": (
        "When the account last signed in — to the platform (password, Google, or the sign-in at registration) or to "
        "the administration site; blank for an account that has not signed in since sign-ins were recorded.",
        "آخر مرة دخل فيها الحساب — إلى المنصة (بكلمة المرور أو عبر Google أو الدخول عند التسجيل) أو إلى موقع "
        "الإدارة؛ ويكون فارغاً لحساب لم يدخل منذ بدء تسجيل مرات الدخول.",
    ),
    "investors.is_test": (
        "Yes for a test or demo account; live figures and reports leave such accounts out unless test data is "
        "included.",
        "نعم لحساب الاختبار أو العرض؛ وتُستبعد هذه الحسابات من الأرقام والتقارير الفعلية ما لم تُضمَّن بيانات "
        "الاختبار.",
    ),

    # ------------------------------------------------------------------ developers
    **_business_party("developers", "developer", "المطور", "للمطور", "DEV", contact_company=True),
    "developers.projects": (
        "The number of projects linked to the developer account; test projects left out.",
        "عدد المشاريع المرتبطة بحساب المطور، دون المشاريع التجريبية.",
        "Count of the non-test projects whose developer is this account.",
        "عدد المشاريع غير التجريبية التي مطورها هذا الحساب.",
    ),
    "developers.properties": (
        "The number of properties linked to the developer account; test properties left out.",
        "عدد العقارات المرتبطة بحساب المطور، دون العقارات التجريبية.",
        "Count of the non-test properties whose developer account is this one.",
        "عدد العقارات غير التجريبية المرتبط بها هذا الحساب كمطور.",
    ),
    **_party_money("developers", "developer", "حساب المطور"),

    # ------------------------------------------------------------------ owners
    **_business_party("owners", "owner", "المالك", "للمالك", "OWN", owner=True),
    "owners.properties": (
        "The number of properties the owner account is linked to as an owner; test properties left out.",
        "عدد العقارات المرتبط بها حساب المالك كمالك، دون العقارات التجريبية.",
        "Count of the owner account's links to non-test properties.",
        "عدد روابط حساب المالك بعقارات غير تجريبية.",
    ),
    **_party_money("owners", "owner", "حساب المالك", joint=True),

    # ------------------------------------------------------------------ liquidity providers
    **_business_party("lps", "provider", "مزود السيولة", "لمزود السيولة", "LPR"),
    "lps.provider": (
        "The provider as named across the Control Center: its company name, or its reference when it has no company "
        "name.",
        "اسم مزود السيولة كما يظهر في مركز التحكم: اسم شركته، أو مرجعه إذا لم يكن له اسم شركة.",
        "The company name; when it is empty, the provider's reference (LPR- followed by the first 12 characters of "
        "its internal identifier).",
        "اسم الشركة؛ وإن كان فارغاً فمرجع المزود (البادئة LPR- يليها أول 12 حرفاً من معرّفه الداخلي).",
    ),
    "lps.used": (
        "Cash the provider paid for units it bought on the liquidity market in completed deals, in US dollars; for "
        "part of an installment plan, the installments it took over are not included. Test deals left out.",
        "النقد الذي دفعه مزود السيولة مقابل الوحدات التي اشتراها من سوق السيولة في صفقات مكتملة، بالدولار "
        "الأمريكي؛ ولجزء من خطة تقسيط لا تدخل الأقساط التي تحملها. دون صفقات الاختبار.",
        "Sum of the values of completed liquidity-market deals in which it was the buyer, excluding deals with a test "
        "seller or a test property.",
        "مجموع قيم صفقات سوق السيولة المكتملة التي كان فيها المشتري، دون الصفقات التي بائعها أو عقارها تجريبي.",
    ),
    "lps.deals": (
        "The number of completed liquidity-market deals in which the provider bought units; test deals left out.",
        "عدد صفقات سوق السيولة المكتملة التي اشترى فيها مزود السيولة وحدات، دون صفقات الاختبار.",
        "Count of completed liquidity-market deals with the provider as buyer, excluding deals with a test seller or "
        "a test property.",
        "عدد صفقات سوق السيولة المكتملة التي كان المزود مشتريها، دون الصفقات التي بائعها أو عقارها تجريبي.",
    ),
    "lps.units": (
        "Units the provider bought on the liquidity market and still holds, including those listed for resale; test "
        "properties left out. Units the same account holds as an investor are not counted.",
        "الوحدات التي اشتراها مزود السيولة من سوق السيولة وما زال يملكها، بما فيها المعروضة لإعادة البيع، دون "
        "العقارات التجريبية. ولا تُحتسب الوحدات التي يملكها الحساب نفسه بصفته مستثمراً.",
        "Sum of the units in the provider's open liquidity-market holdings (held, or listed on either market), "
        "excluding test properties.",
        "مجموع الوحدات في حيازات المزود المفتوحة من سوق السيولة (المحتفظ بها أو المعروضة في أي من السوقين)، دون "
        "العقارات التجريبية.",
    ),
    "lps.deposited": (
        "Running total of the deposits credited to the provider's balance, in US dollars.",
        "الإجمالي التراكمي للإيداعات المضافة إلى رصيد مزود السيولة، بالدولار الأمريكي.",
    ),
    "lps.withdrawn": (
        "Running total of the provider's withdrawals that were paid out, in US dollars; a withdrawal not paid out yet "
        "is not in it.",
        "الإجمالي التراكمي لسحوبات مزود السيولة التي صُرفت، بالدولار الأمريكي؛ ولا يشمل السحب الذي لم يُصرف بعد.",
    ),
    "lps.earnings": (
        "Running total of the provider's earnings, in US dollars: profit on units it sold (a loss lowers it), its "
        "share of deal fees and the rental returns on its units.",
        "الإجمالي التراكمي لأرباح مزود السيولة، بالدولار الأمريكي: الربح من الوحدات التي باعها (والخسارة "
        "تنقصه)، وحصته من رسوم الصفقات، والعوائد الإيجارية على وحداته.",
    ),
    "lps.business_type": (
        "The type of business the provider declared; blank when not given.",
        "نوع النشاط التجاري الذي أعلنه مزود السيولة، ويكون فارغاً إذا لم يُذكر.",
    ),
    "lps.registration_no": (
        "The provider's commercial registration number; blank when not given.",
        "رقم السجل التجاري لمزود السيولة، ويكون فارغاً إذا لم يُذكر.",
    ),
    "lps.tax_id": (
        "The provider's tax identification number; blank when not given.",
        "الرقم الضريبي لمزود السيولة، ويكون فارغاً إذا لم يُذكر.",
    ),
    "lps.business_address": (
        "The provider's business address; blank when not given.",
        "عنوان منشأة مزود السيولة، ويكون فارغاً إذا لم يُذكر.",
    ),
    "lps.source_of_funds": (
        "Where the provider's money comes from, as declared; blank when not given.",
        "مصدر أموال مزود السيولة كما أعلنه، ويكون فارغاً إذا لم يُذكر.",
    ),
    "lps.bank": (
        "The bank holding the account the provider's payouts are sent to; blank when not given.",
        "البنك الذي فيه الحساب الذي تُصرف إليه أموال مزود السيولة، ويكون فارغاً إذا لم يُذكر.",
    ),
    "lps.bank_holder": (
        "The name on the bank account the provider is paid to; blank when not given.",
        "اسم صاحب الحساب البنكي الذي تُصرف إليه أموال مزود السيولة، ويكون فارغاً إذا لم يُذكر.",
    ),
    "lps.bank_iban": (
        "The IBAN of the provider's payout bank account, shown by its last four characters only; blank when not "
        "given.",
        "رقم IBAN لحساب الصرف البنكي لمزود السيولة، ولا تظهر منه إلا آخر أربعة أحرف؛ ويكون فارغاً إذا لم يُذكر.",
        "The stored IBAN with all but its last four characters hidden, for every reader.",
        "رقم IBAN المحفوظ مع إخفاء كل أحرفه عدا آخر أربعة، لكل من يطّلع عليه.",
    ),
    "lps.bank_number": (
        "The number of the provider's payout bank account, shown by its last four characters only; blank when not "
        "given.",
        "رقم حساب الصرف البنكي لمزود السيولة، ولا تظهر منه إلا آخر أربعة أحرف؛ ويكون فارغاً إذا لم يُذكر.",
        "The stored account number with all but its last four characters hidden, for every reader.",
        "رقم الحساب المحفوظ مع إخفاء كل أحرفه عدا آخر أربعة، لكل من يطّلع عليه.",
    ),
    "lps.bank_swift": (
        "The SWIFT (BIC) code of the provider's bank; blank when not given.",
        "رمز SWIFT لبنك مزود السيولة، ويكون فارغاً إذا لم يُذكر.",
    ),
    "lps.bank_country": (
        "The country of the provider's bank; blank when not given.",
        "دولة بنك مزود السيولة، وتكون فارغة إذا لم تُذكر.",
    ),
    "lps.bank_currency": (
        "The currency of the provider's payout bank account (US dollars unless changed).",
        "عملة حساب الصرف البنكي لمزود السيولة (الدولار الأمريكي ما لم تُغيَّر).",
    ),
    "lps.bank_routing": (
        "The bank's local routing code (for example a US routing number, a UK sort code or an Indian IFSC); blank "
        "when not given.",
        "رمز التوجيه المحلي للبنك (مثل رقم التوجيه الأمريكي أو رمز الفرع البريطاني أو رمز IFSC الهندي)، ويكون "
        "فارغاً إذا لم يُذكر.",
    ),
    "lps.bank_address": (
        "The address of the provider's bank; blank when not given.",
        "عنوان بنك مزود السيولة، ويكون فارغاً إذا لم يُذكر.",
    ),
    "lps.bank_intermediary": (
        "The SWIFT code of the intermediary bank for transfers to the provider's bank; blank when there is none.",
        "رمز SWIFT للبنك الوسيط في التحويلات إلى بنك مزود السيولة، ويكون فارغاً إذا لم يوجد.",
    ),
    "lps.beneficiary_address": (
        "The address of the payout account's holder (the beneficiary); blank when not given.",
        "عنوان صاحب حساب الصرف (المستفيد)، ويكون فارغاً إذا لم يُذكر.",
    ),
    "lps.crypto_wallet": (
        "The crypto wallet address the provider gave for its payouts; blank when none.",
        "عنوان محفظة الكريبتو التي حددها مزود السيولة لصرف أمواله، ويكون فارغاً إذا لم يحدد.",
    ),
    "lps.crypto_network": (
        "The blockchain network of the provider's payout crypto wallet; blank when none.",
        "شبكة البلوكشين لمحفظة الكريبتو التي تُصرف إليها أموال مزود السيولة، وتكون فارغة إذا لم تُحدد.",
    ),
    "lps.custody_wallet": (
        "The address of the wallet the platform keeps for the provider's account on the blockchain, where its units "
        "are held; blank when none has been created.",
        "عنوان المحفظة التي تحتفظ بها المنصة لحساب مزود السيولة على البلوكشين، وفيها وحداته؛ ويكون فارغاً إذا لم "
        "تُنشأ بعد.",
    ),

    # ------------------------------------------------------------------ partners
    **_business_party("partners", "partner", "الشريك", "للشريك", "PTN", directory=True, contact_company=True),

    # ------------------------------------------------------------------ brokers
    "brokers.ref": _ref("BRK", "broker", "للوسيط"),
    "brokers.name": (
        "The broker's name as given in the broker application.",
        "اسم الوسيط كما ورد في طلب الوساطة.",
    ),
    "brokers.email": (
        "The contact e-mail given in the broker application; the account's sign-in e-mail when the record was "
        "created from a role application.",
        "البريد الإلكتروني للتواصل كما ورد في طلب الوساطة؛ والبريد الذي يدخل به الحساب إذا أُنشئ السجل من طلب دور.",
    ),
    "brokers.residence": (
        "The country the broker lives in; blank when it has not been given.",
        "الدولة التي يقيم فيها الوسيط، وتكون فارغة إذا لم تُذكر.",
        "The country given in the broker's identity verification form; when that is empty, the country in its "
        "account settings.",
        "الدولة المذكورة في نموذج التحقق من هوية الوسيط؛ وإن كانت فارغة فالدولة المذكورة في إعدادات حسابه.",
    ),
    "brokers.status": (
        "Whether the broker is approved: pending, approved, rejected or suspended. An admin approves its role "
        "application, or approves its licence once its identity verification is approved; commissions are credited "
        "only while it is approved.",
        "هل الوسيط معتمد: قيد الانتظار أو معتمد أو مرفوض أو موقوف. يعتمد أحد المسؤولين طلب الدور الخاص به، أو يعتمد "
        "ترخيصه بعد اعتماد التحقق من هويته؛ ولا تُضاف العمولات إلا ما دام معتمداً.",
    ),
    "brokers.code": (
        "The broker's unique referral code, created automatically; an investor who registers through the broker's "
        "link (/ref/ followed by the code) is linked to the broker permanently.",
        "كود الإحالة الفريد للوسيط، ويُنشأ تلقائياً؛ والمستثمر الذي يسجل عبر رابط الوسيط (/ref/ متبوعاً بالكود) "
        "يرتبط به بشكل دائم.",
    ),
    "brokers.rate": (
        "The broker's own commission percentage, used only for a property that has no commission rate of its own "
        "(1.5% unless changed).",
        "نسبة العمولة الخاصة بالوسيط، وتُستخدم فقط للعقار الذي ليست له نسبة عمولة خاصة به (1.5% ما لم تُغيَّر).",
    ),
    "brokers.license": (
        "The number of the professional licence the broker submitted; blank when not given.",
        "رقم الترخيص المهني الذي قدّمه الوسيط، ويكون فارغاً إذا لم يُذكر.",
    ),
    "brokers.license_expiry": (
        "The expiry date of the broker's professional licence, as given; blank when not given.",
        "تاريخ انتهاء الترخيص المهني للوسيط كما ورد، ويكون فارغاً إذا لم يُذكر.",
    ),
    "brokers.commissions": (
        "Commission credited to the broker on payments by the investors it referred, at every stage (accrued, "
        "approved or paid), in US dollars.",
        "العمولة المضافة للوسيط على مدفوعات المستثمرين الذين أحالهم، في كل المراحل (مستحقة أو معتمدة أو مدفوعة)، "
        "بالدولار الأمريكي.",
        "Sum of the commission amounts of all the broker's commission records.",
        "مجموع مبالغ العمولة في كل سجلات عمولة الوسيط.",
    ),
    "brokers.accrued_open": (
        "Commission credited to the broker but not yet approved by staff, less any part the broker has already "
        "withdrawn, in US dollars.",
        "العمولة المضافة للوسيط ولم يعتمدها الموظفون بعد، ناقص أي جزء سحبه الوسيط بالفعل، بالدولار الأمريكي.",
        "Commission − the amount already paid out, over the broker's commission records still awaiting approval.",
        "العمولة ناقص المبلغ المصروف منها، على سجلات عمولة الوسيط التي ما زالت بانتظار الاعتماد.",
    ),
    "brokers.approved_open": (
        "Commission approved by staff and not yet paid out, less any part already withdrawn, in US dollars.",
        "العمولة التي اعتمدها الموظفون ولم تُصرف بعد، ناقص أي جزء سُحب بالفعل، بالدولار الأمريكي.",
        "Commission − the amount already paid out, over the broker's approved commission records.",
        "العمولة ناقص المبلغ المصروف منها، على سجلات عمولة الوسيط المعتمدة.",
    ),
    "brokers.applied": (
        "When the broker's record was created: when it applied on the broker pages, or when an admin approved its "
        "role application.",
        "تاريخ ووقت إنشاء سجل الوسيط: عند تقديم طلبه عبر صفحات الوساطة، أو عند اعتماد أحد المسؤولين طلب الدور الخاص "
        "به.",
    ),
}
