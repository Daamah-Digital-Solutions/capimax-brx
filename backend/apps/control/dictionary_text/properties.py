"""Dictionary text for the datasets in datasets/properties.py (M14-C1)."""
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


def _developer(of_en: str, of_ar: str) -> tuple:
    """The developer account a property / project is linked to, named as in the developers register."""
    return (
        f"The developer account linked to the {of_en}, by company name (or contact name when it has none); blank "
        "when no developer account is linked.",
        f"حساب المطور المرتبط ب{of_ar}، باسم الشركة (أو اسم جهة الاتصال إن لم يكن له اسم شركة)، ويكون فارغاً إذا "
        "لم يُربط حساب مطور.",
        "The linked developer account's company name; when that is empty, its contact name.",
        "اسم شركة حساب المطور المرتبط؛ وإن كان فارغاً فاسم جهة الاتصال.",
    )


DATASETS = {
    "projects": (
        "One row per project (a development that groups one or more properties): its developer, location, status, "
        "value, completion and the properties linked to it.",
        "صف لكل مشروع (تطوير عقاري يضم عقاراً أو أكثر): المطور والموقع والحالة والقيمة ونسبة الإنجاز والعقارات "
        "المرتبطة به.",
    ),
    "prices": (
        "One row per recorded change of a property's unit price: the price before and after, when it takes effect, "
        "the offering phase and who recorded it. Changes are never edited or deleted; a mistake is corrected by "
        "recording a new price.",
        "صف لكل تغيير مسجَّل في سعر وحدة عقار: السعر قبله وبعده، ووقت سريانه، ومرحلة الطرح، ومن سجّله. ولا "
        "تُعدَّل التغييرات ولا تُحذف؛ ويُصحَّح الخطأ بتسجيل سعر جديد.",
    ),
    "property_documents": (
        "One row per document listed in a property's data room: its name, type and date, and whether a file can be "
        "downloaded.",
        "صف لكل مستند مدرج في غرفة بيانات العقار: اسمه ونوعه وتاريخه، وهل يوجد ملف قابل للتحميل.",
    ),
    "construction_phases": (
        "One row per construction phase a property publishes: its dates, progress, published status and unit price, "
        "and whether it is done, past its date, under way or not started.",
        "صف لكل مرحلة إنشاء يعلنها العقار: تواريخها ونسبة إنجازها وحالتها المعلنة وسعر الوحدة فيها، وهل هي منجزة "
        "أو تجاوزت موعدها أو قيد التنفيذ أو لم تبدأ.",
    ),
    "construction_milestones": (
        "One row per construction milestone a property shows its investors; a milestone is reached once the "
        "property's construction progress gets to its percentage.",
        "صف لكل معلم إنشاء يعرضه العقار لمستثمريه؛ ويتحقق المعلم عندما يبلغ تقدم إنشاء العقار نسبته.",
    ),
    "valuations": (
        "One row per valuation report of a property: its date, amount and appraiser, shown beside the property's "
        "current approved value.",
        "صف لكل تقرير تقييم لعقار: تاريخه وقيمته والمقيّم، بجانب القيمة المعتمدة الحالية للعقار.",
    ),
    "insurance": (
        "One row per property with insurance details: whether its insurance is active, the insurer, policy number, "
        "coverage amount, reinsurer and valuation firm.",
        "صف لكل عقار له بيانات تأمين: هل تأمينه ساري، وشركة التأمين، ورقم الوثيقة، ومبلغ التغطية، ومعيد التأمين، "
        "وشركة التقييم.",
    ),
    "rent_periods": (
        "One row per rental period recorded for a property: rent collected, expenses, the amount distributed to "
        "investors, what remains, and the expected and realised yield.",
        "صف لكل فترة إيجار مسجلة لعقار: الإيجار المحصل، والمصروفات، والمبلغ الموزع على المستثمرين، والمتبقي، "
        "والعائد المتوقع والمحقق.",
    ),
    "contracts": (
        "One row per property smart contract deployed on the blockchain: its address, network and deployment, the "
        "units issued on it against the platform's record, its state (active or paused) and its audit report.",
        "صف لكل عقد ذكي لعقار منشور على البلوكشين: عنوانه وشبكته وبيانات نشره، والوحدات الصادرة عليه مقارنة بسجل "
        "المنصة، وحالته (نشط أو موقوف مؤقتاً)، وتقرير تدقيقه.",
    ),
    "listing_requests": (
        "One row per property an owner or developer has submitted, or is drafting, for listing on the platform: its "
        "type, location and declared value, the review status and dates, and the property it was published as.",
        "صف لكل عقار قدّمه مالك أو مطور لإدراجه في المنصة، أو ما زال يعدّه كمسودة: نوعه وموقعه وقيمته المعلنة، "
        "وحالة المراجعة وتواريخها، والعقار الذي نُشر به.",
    ),
}


FIELDS = {
    # ------------------------------------------------------------------ properties
    "properties.ref": _ref("PRP", "property", "للعقار"),
    "properties.name": (
        "The property's name as published; an Arabic reader sees its Arabic name where one is entered.",
        "اسم العقار كما يُنشر، ويرى القارئ العربي اسمه العربي إن أُدخل.",
    ),
    "properties.name_ar": (
        "The property's name in Arabic, as entered; blank when none is entered (screens then show the English name).",
        "اسم العقار بالعربية كما أُدخل، ويكون فارغاً إذا لم يُدخل (وتعرض الشاشات حينها الاسم الإنجليزي).",
    ),
    "properties.slug": (
        "The property's code: a short unique identifier made from its English name when it was first saved, used in "
        "its links and in the records of units held.",
        "كود العقار: معرّف قصير فريد يُنشأ من اسمه الإنجليزي عند حفظه أول مرة، ويُستخدم في روابطه وفي سجلات "
        "الوحدات المملوكة.",
    ),
    "properties.country": (
        "The country where the property is located; blank when not set.",
        "الدولة التي يقع فيها العقار، وتكون فارغة إذا لم تُحدد.",
    ),
    "properties.city": (
        "The city where the property is located; blank when not entered.",
        "المدينة التي يقع فيها العقار، وتكون فارغة إذا لم تُدخل.",
    ),
    "properties.location": (
        "The property's location as written on the property; an Arabic reader sees the Arabic text where one is "
        "entered. Blank when not entered.",
        "موقع العقار كما كُتب في بيانات العقار، ويرى القارئ العربي النص العربي إن أُدخل. ويكون فارغاً إذا لم "
        "يُدخل.",
    ),
    "properties.project": (
        "The project the property belongs to; blank when it is not linked to a project.",
        "المشروع الذي ينتمي إليه العقار، ويكون فارغاً إذا لم يُربط بمشروع.",
    ),
    "properties.developer": _developer("property", "العقار"),
    "properties.owners": (
        "The number of owner accounts linked to the property; 0 when none is linked.",
        "عدد حسابات الملاك المرتبطة بالعقار، وصفر إذا لم يُربط أي حساب.",
        "Count of the property's links to owner accounts.",
        "عدد روابط العقار بحسابات الملاك.",
    ),
    "properties.legal_entity": (
        "The property's own legal entity (for example its special-purpose company), to which the property's money "
        "entries are booked; blank when none is entered.",
        "الكيان القانوني الخاص بالعقار (مثل شركته ذات الغرض الخاص)، وتُسجَّل القيود المالية للعقار باسمه؛ ويكون "
        "فارغاً إذا لم يُدخل.",
    ),
    "properties.model": (
        "The investment model the property is offered under: ready property, ready portfolio, installment, phasing, "
        "future, option, shared with owner or construction portfolio; blank when not set.",
        "نموذج الاستثمار الذي يُطرح به العقار: عقار جاهز، أو محفظة جاهزة، أو تقسيط، أو مراحل، أو مستقبلي، أو خيار، "
        "أو مشترك مع المالك، أو محفظة قيد الإنشاء؛ ويكون فارغاً إذا لم يُحدد.",
    ),
    "properties.construction": (
        "The construction stage entered for the property: planned, under construction or completed; blank when not "
        "entered.",
        "مرحلة الإنشاء المدخلة للعقار: مخطط أو قيد الإنشاء أو مكتمل، وتكون فارغة إذا لم تُدخل.",
    ),
    "properties.offering": (
        "The status of the property's offering: upcoming, open, paused, closed or sold out; blank when not entered.",
        "حالة طرح العقار: قادم أو مفتوح أو متوقف أو مغلق أو مباع بالكامل، وتكون فارغة إذا لم تُدخل.",
    ),
    "properties.value": (
        "The property's approved value, in its own currency shown in the Value currency column; the totals row adds "
        "it up only when the rows share one currency.",
        "القيمة المعتمدة للعقار بعملته الخاصة الظاهرة في عمود عملة القيمة؛ ولا يجمعها صف الإجمالي إلا إذا كانت "
        "الصفوف بعملة واحدة.",
    ),
    "properties.currency": (
        "The three-letter code of the currency the approved value is stated in (US dollars unless another is set).",
        "الرمز الثلاثي للعملة التي ذُكرت بها القيمة المعتمدة (الدولار الأمريكي ما لم تُحدد عملة أخرى).",
    ),
    "properties.price": (
        "The current price of one unit, in US dollars.",
        "السعر الحالي للوحدة الواحدة بالدولار الأمريكي.",
    ),
    "properties.supply": (
        "The number of units the property is divided into and offered: approved value ÷ unit price in whole units, "
        "set when the property is saved and fixed once it has sales or a recorded price change.",
        "عدد الوحدات التي يُقسم إليها العقار وتُطرح: القيمة المعتمدة ÷ سعر الوحدة بوحدات كاملة، تُحدد عند حفظ "
        "العقار وتثبت بمجرد وجود مبيعات أو تغيير مسجَّل في السعر.",
    ),
    "properties.sold": (
        "Units sold from the property's offering; test accounts left out.",
        "الوحدات المباعة من طرح العقار، دون حسابات الاختبار.",
        "Sum of the units in completed purchases of the property from its offering by non-test accounts; resales on "
        "the markets, gifts, family transfers and inheritances are left out, and an installment plan split into "
        "parts counts once.",
        "مجموع الوحدات في عمليات الشراء المكتملة للعقار من طرحه من حسابات غير تجريبية؛ دون إعادة البيع في الأسواق "
        "والهدايا والتحويلات العائلية والميراث، وخطة التقسيط المقسّمة إلى أجزاء تُحسب مرة واحدة.",
    ),
    "properties.last_valuation": (
        "The amount of the most recent valuation report recorded for the property, shown in US dollars; blank when "
        "it has none.",
        "قيمة أحدث تقرير تقييم مسجل للعقار، معروضة بالدولار الأمريكي، وتكون فارغة إذا لم يوجد تقرير.",
        "The amount of the property's valuation report with the latest date.",
        "قيمة تقرير التقييم الأحدث تاريخاً للعقار.",
    ),
    "properties.last_valuation_date": (
        "The date of the most recent valuation report recorded for the property; blank when it has none.",
        "تاريخ أحدث تقرير تقييم مسجل للعقار، ويكون فارغاً إذا لم يوجد تقرير.",
        "The latest date among the property's valuation reports.",
        "أحدث تاريخ بين تقارير تقييم العقار.",
    ),
    "properties.insured": (
        "Yes when the property's insurance is marked as active; No otherwise.",
        "نعم إذا كان تأمين العقار مسجلاً كساري، ولا في غير ذلك.",
    ),
    "properties.sales": (
        "The value of the units sold from the property's offering at the price they were bought at, in US dollars; "
        "an installment purchase counts at its full value. Fees excluded, test accounts left out.",
        "قيمة الوحدات المباعة من طرح العقار بالسعر الذي اشتُريت به، بالدولار الأمريكي؛ والشراء بالتقسيط يُحسب "
        "بكامل قيمته. دون الرسوم وحسابات الاختبار.",
        "Sum of the unit value of completed purchases of the property from its offering by non-test accounts; "
        "resales and transfers between investors are left out.",
        "مجموع قيمة الوحدات في عمليات الشراء المكتملة للعقار من طرحه من حسابات غير تجريبية، دون إعادة البيع "
        "والتحويلات بين المستثمرين.",
    ),
    "properties.buyers": (
        "The number of different investors who bought from the property's offering, each counted once; test and "
        "staff accounts left out.",
        "عدد المستثمرين المختلفين الذين اشتروا من طرح العقار، كل مستثمر مرة واحدة، دون حسابات الاختبار والموظفين.",
        "Count of distinct accounts with a completed purchase from the property's offering, excluding test, staff and "
        "administrator accounts. Buying part of an installment plan counts, unless the plan had been taken over whole "
        "before that part was sold.",
        "عدد الحسابات المختلفة التي لها عملية شراء مكتملة من طرح العقار، دون حسابات الاختبار والموظفين والمسؤولين. "
        "ويُحتسب شراء جزء من خطة تقسيط، إلا إذا كانت الخطة قد انتقلت كاملة إلى شخص آخر قبل بيع ذلك الجزء.",
    ),
    "properties.holders": (
        "The number of different accounts holding units of the property now, however acquired; liquidity providers "
        "included, test accounts left out.",
        "عدد الحسابات المختلفة التي تملك وحدات في العقار الآن أياً كانت طريقة الحصول عليها، بما فيها مزودو السيولة "
        "ودون حسابات الاختبار.",
        "Count of distinct non-test accounts with an active holding of more than zero units of the property.",
        "عدد الحسابات غير التجريبية المختلفة التي لها حيازة نشطة بأكثر من صفر وحدة في العقار.",
    ),
    "properties.expected_yield": (
        "The expected annual yield, in percent, published for the property; blank when not set.",
        "العائد السنوي المتوقع بالنسبة المئوية كما نُشر للعقار، ويكون فارغاً إذا لم يُحدد.",
    ),
    "properties.contract": (
        "The address of the property's smart contract on the blockchain; blank when no contract has been deployed "
        "for it.",
        "عنوان العقد الذكي للعقار على البلوكشين، ويكون فارغاً إذا لم يُنشر له عقد.",
    ),
    "properties.published": (
        "Yes when the property is published on the platform; No when it is a draft or has been unpublished (hidden, "
        "with everything kept).",
        "نعم إذا كان العقار منشوراً على المنصة، ولا إذا كان مسودة أو أُلغي نشره (مخفي مع الاحتفاظ بكل بياناته).",
    ),
    "properties.created": (
        "When the property record was created.",
        "تاريخ ووقت إنشاء سجل العقار.",
    ),

    # ------------------------------------------------------------------ projects
    "projects.ref": _ref("PRJ", "project", "للمشروع"),
    "projects.name": (
        "The project's name; an Arabic reader sees its Arabic name where one is entered.",
        "اسم المشروع، ويرى القارئ العربي اسمه العربي إن أُدخل.",
    ),
    "projects.developer": _developer("project", "المشروع"),
    "projects.country": (
        "The country of the project, as entered; blank when not entered.",
        "دولة المشروع كما أُدخلت، وتكون فارغة إذا لم تُدخل.",
    ),
    "projects.city": (
        "The city of the project, as entered; blank when not entered.",
        "مدينة المشروع كما أُدخلت، وتكون فارغة إذا لم تُدخل.",
    ),
    "projects.status": (
        "The project's stage: planning, under construction, completed or operating.",
        "مرحلة المشروع: تخطيط أو قيد الإنشاء أو مكتمل أو تشغيلي.",
    ),
    "projects.value": (
        "The project's total value in US dollars, as entered; blank when not entered.",
        "القيمة الإجمالية للمشروع بالدولار الأمريكي كما أُدخلت، وتكون فارغة إذا لم تُدخل.",
    ),
    "projects.completion": (
        "How far the project is completed, in percent, as entered (0 until updated).",
        "نسبة إنجاز المشروع المئوية كما أُدخلت (صفر حتى تُحدَّث).",
    ),
    "projects.properties": (
        "The number of properties linked to the project, test properties left out (as in its offering value).",
        "عدد العقارات المرتبطة بالمشروع، دون العقارات التجريبية (كما في قيمة طرحه).",
        "Count of the project's properties that are not test properties.",
        "عدد عقارات المشروع غير التجريبية.",
    ),
    "projects.approved_value": (
        "The approved values of the project's properties added together, test properties left out; the amounts are "
        "added as recorded, without currency conversion.",
        "مجموع القيم المعتمدة لعقارات المشروع دون العقارات التجريبية؛ وتُجمع المبالغ كما سُجلت دون تحويل بين "
        "العملات.",
        "Sum of the approved values of the project's non-test properties.",
        "مجموع القيم المعتمدة لعقارات المشروع غير التجريبية.",
    ),
    "projects.expected_completion": (
        "The date the project is expected to be completed, as entered; blank when not entered.",
        "التاريخ المتوقع لإنجاز المشروع كما أُدخل، ويكون فارغاً إذا لم يُدخل.",
    ),

    # ------------------------------------------------------------------ unit price history
    "prices.property": (
        "The property whose unit price changed.",
        "العقار الذي تغيّر سعر وحدته.",
    ),
    "prices.effective": (
        "When the new price takes effect; unless another time is given, the moment the change was recorded.",
        "وقت سريان السعر الجديد؛ وهو لحظة تسجيل التغيير ما لم يُحدد وقت آخر.",
    ),
    "prices.previous": (
        "The unit price before this change, in US dollars.",
        "سعر الوحدة قبل هذا التغيير بالدولار الأمريكي.",
    ),
    "prices.price": (
        "The unit price set by this change, in US dollars.",
        "سعر الوحدة الذي حدده هذا التغيير بالدولار الأمريكي.",
    ),
    "prices.phase": (
        "The offering phase the price belongs to; an Arabic reader sees its Arabic name where entered. Blank when no "
        "phase applies.",
        "مرحلة الطرح التي ينتمي إليها السعر، ويرى القارئ العربي اسمها العربي إن أُدخل؛ وتكون فارغة إذا لم تنطبق "
        "مرحلة.",
        "The name of the phase linked to the price change, else the phase name typed with it. A change is linked to "
        "the phase of the same name, else to the phase whose dates include its effective date.",
        "اسم المرحلة المرتبطة بتغيير السعر، وإلا اسم المرحلة المكتوب معه. ويُربط التغيير بالمرحلة التي تحمل الاسم "
        "نفسه، وإلا بالمرحلة التي تشمل تواريخها تاريخ سريانه.",
    ),
    "prices.note": (
        "The one-line note to investors recorded with the change; blank when none.",
        "الملاحظة الموجهة للمستثمرين المسجلة مع التغيير، وتكون فارغة إذا لم توجد.",
    ),
    "prices.by": (
        "The e-mail of the staff account that recorded the change; blank when not known.",
        "البريد الإلكتروني لحساب الموظف الذي سجّل التغيير، ويكون فارغاً إذا لم يُعرف.",
    ),

    # ------------------------------------------------------------------ property documents
    "property_documents.property": (
        "The property whose data room lists the document.",
        "العقار الذي تُدرج غرفة بياناته المستند.",
    ),
    "property_documents.name": (
        "The document's name; an Arabic reader sees its Arabic name where one is entered.",
        "اسم المستند، ويرى القارئ العربي اسمه العربي إن أُدخل.",
    ),
    "property_documents.type": (
        "The kind of document, such as valuation, legal, insurance, financial, construction, brochure, lease "
        "agreement, due diligence or smart contract audit.",
        "نوع المستند، مثل التقييم أو القانوني أو التأمين أو المالي أو الإنشاء أو الكتيّب أو عقد الإيجار أو العناية "
        "الواجبة أو تدقيق العقد الذكي.",
    ),
    "property_documents.date": (
        "The date entered for the document (the day it was added, unless changed).",
        "التاريخ المدخل للمستند (يوم إضافته ما لم يُغيَّر).",
    ),
    "property_documents.has_file": (
        "Yes when the document has an uploaded file or a download link; No when it is listed without one.",
        "نعم إذا كان للمستند ملف مرفوع أو رابط تحميل، ولا إذا كان مدرجاً بدونهما.",
        "No when the document has neither an uploaded file nor a link; Yes otherwise.",
        "لا إذا لم يكن للمستند ملف مرفوع ولا رابط، ونعم في غير ذلك.",
    ),
    "property_documents.link": (
        "The address the document downloads from; blank when it has neither a file nor a link.",
        "العنوان الذي يُحمَّل منه المستند، ويكون فارغاً إذا لم يكن له ملف ولا رابط.",
        "The uploaded file's address when there is one; otherwise the link entered for the document.",
        "عنوان الملف المرفوع إن وُجد، وإلا الرابط المدخل للمستند.",
    ),

    # ------------------------------------------------------------------ construction phases
    "construction_phases.property": (
        "The property that publishes the phase.",
        "العقار الذي يعلن المرحلة.",
    ),
    "construction_phases.project": (
        "The project of the phase's property; blank when the property is not linked to a project.",
        "مشروع العقار صاحب المرحلة، ويكون فارغاً إذا لم يُربط العقار بمشروع.",
    ),
    "construction_phases.phase": (
        "The phase's name as published; an Arabic reader sees its Arabic name where one is entered.",
        "اسم المرحلة كما أُعلن، ويرى القارئ العربي اسمها العربي إن أُدخل.",
    ),
    "construction_phases.start": (
        "The date the phase starts.",
        "تاريخ بدء المرحلة.",
    ),
    "construction_phases.end": (
        "The date the phase is due to be completed.",
        "التاريخ المحدد لإنجاز المرحلة.",
    ),
    "construction_phases.progress": (
        "How far the phase has progressed, in percent, as published (0 until updated).",
        "نسبة إنجاز المرحلة المئوية كما أُعلنت (صفر حتى تُحدَّث).",
    ),
    "construction_phases.status": (
        "The status published for the phase: completed, current or upcoming.",
        "الحالة المعلنة للمرحلة: مكتملة أو جارية أو قادمة.",
    ),
    "construction_phases.token_price": (
        "The unit price that applies during this phase, in US dollars.",
        "سعر الوحدة الذي يسري خلال هذه المرحلة بالدولار الأمريكي.",
    ),

    # ------------------------------------------------------------------ construction milestones
    "construction_milestones.property": (
        "The property that shows the milestone.",
        "العقار الذي يعرض المعلم.",
    ),
    "construction_milestones.project": (
        "The project of the milestone's property; blank when the property is not linked to a project.",
        "مشروع العقار صاحب المعلم، ويكون فارغاً إذا لم يُربط العقار بمشروع.",
    ),
    "construction_milestones.milestone": (
        "The milestone's name; an Arabic reader sees its Arabic name where one is entered.",
        "اسم المعلم، ويرى القارئ العربي اسمه العربي إن أُدخل.",
    ),
    "construction_milestones.threshold": (
        "The construction progress, in percent, at which the milestone shows as reached.",
        "نسبة تقدم الإنشاء التي يظهر عندها المعلم متحققاً.",
    ),
    "construction_milestones.progress": (
        "The property's current construction progress, in percent, as entered on the property; blank when not "
        "entered.",
        "نسبة تقدم إنشاء العقار الحالية كما أُدخلت في العقار، وتكون فارغة إذا لم تُدخل.",
    ),
    "construction_milestones.reached": (
        "Whether the property's construction progress has reached the milestone's percentage; blank when the "
        "property has no construction progress entered.",
        "هل بلغ تقدم إنشاء العقار نسبة المعلم؛ ويكون فارغاً إذا لم يُدخل للعقار تقدم إنشاء.",
        "Yes when the property's construction progress is at or above the milestone's percentage; No when it is "
        "below.",
        "نعم إذا كان تقدم إنشاء العقار مساوياً لنسبة المعلم أو أعلى منها، ولا إذا كان أقل.",
    ),

    # ------------------------------------------------------------------ valuations
    "valuations.property": (
        "The property that was valued.",
        "العقار الذي جرى تقييمه.",
    ),
    "valuations.date": (
        "The date of the valuation report.",
        "تاريخ تقرير التقييم.",
    ),
    "valuations.valuation": (
        "The value the appraiser gave the property in this report, as entered and shown in US dollars.",
        "القيمة التي قدّرها المقيّم للعقار في هذا التقرير، كما أُدخلت ومعروضة بالدولار الأمريكي.",
    ),
    "valuations.appraiser": (
        "The appraiser who made the valuation, as entered.",
        "المقيّم الذي أعدّ التقييم، كما أُدخل.",
    ),
    "valuations.approved_value": (
        "The property's approved value today, in its own currency shown in the Value currency column: the current "
        "figure, not the one on the valuation date.",
        "القيمة المعتمدة للعقار اليوم بعملته الظاهرة في عمود عملة القيمة: وهي القيمة الحالية وليست قيمته في تاريخ "
        "التقييم.",
    ),
    "valuations.currency": (
        "The three-letter code of the currency of the property's approved value.",
        "الرمز الثلاثي لعملة القيمة المعتمدة للعقار.",
    ),

    # ------------------------------------------------------------------ insurance
    "insurance.property": (
        "The insured property.",
        "العقار المؤمَّن عليه.",
    ),
    "insurance.active": (
        "Yes when the property's insurance is marked as active on the property; No otherwise.",
        "نعم إذا كان تأمين العقار مسجلاً كساري في بيانات العقار، ولا في غير ذلك.",
    ),
    "insurance.provider": (
        "The insurance company that issued the policy, as entered.",
        "شركة التأمين التي أصدرت الوثيقة، كما أُدخلت.",
    ),
    "insurance.policy": (
        "The insurance policy number; blank when not entered.",
        "رقم وثيقة التأمين، ويكون فارغاً إذا لم يُدخل.",
    ),
    "insurance.coverage": (
        "The amount the policy covers, as entered and shown in US dollars; 0 when not entered.",
        "المبلغ الذي تغطيه الوثيقة، كما أُدخل ومعروض بالدولار الأمريكي، وصفر إذا لم يُدخل.",
    ),
    "insurance.reinsurer": (
        "The reinsurer behind the policy; blank when not entered.",
        "معيد التأمين للوثيقة، ويكون فارغاً إذا لم يُدخل.",
    ),
    "insurance.valuation_firm": (
        "The valuation firm named with the property's insurance details; blank when not entered.",
        "شركة التقييم المذكورة في بيانات تأمين العقار، وتكون فارغة إذا لم تُدخل.",
    ),

    # ------------------------------------------------------------------ rent periods
    "rent_periods.property": (
        "The property the rental period belongs to.",
        "العقار الذي تتبعه فترة الإيجار.",
    ),
    "rent_periods.period": (
        "The period's name as entered, such as a quarter; blank when not entered.",
        "اسم الفترة كما أُدخل، مثل ربع سنة، ويكون فارغاً إذا لم يُدخل.",
    ),
    "rent_periods.start": (
        "The first day of the rental period.",
        "أول يوم في فترة الإيجار.",
    ),
    "rent_periods.end": (
        "The last day of the rental period.",
        "آخر يوم في فترة الإيجار.",
    ),
    "rent_periods.collected": (
        "Rent collected for the property in the period, in US dollars, as entered.",
        "الإيجار المحصل للعقار خلال الفترة بالدولار الأمريكي، كما أُدخل.",
    ),
    "rent_periods.expenses": (
        "Expenses charged against the period's rent, in US dollars, as entered.",
        "المصروفات المحمّلة على إيجار الفترة بالدولار الأمريكي، كما أُدخلت.",
    ),
    "rent_periods.distributed": (
        "The amount distributed to investors for the period, in US dollars; 0 when no distribution is linked to it.",
        "المبلغ الموزع على المستثمرين عن الفترة بالدولار الأمريكي، وصفر إذا لم يُربط بها توزيع.",
        "The total pool of the distribution linked to the period; 0 when none is linked.",
        "إجمالي مبلغ التوزيع المرتبط بالفترة، وصفر إذا لم يُربط توزيع.",
    ),
    "rent_periods.remaining": (
        "What is left of the period's rent after expenses and the distribution, in US dollars; negative when more "
        "went out than was collected.",
        "ما تبقى من إيجار الفترة بعد المصروفات والتوزيع بالدولار الأمريكي، ويكون سالباً إذا خرج أكثر مما حُصّل.",
        "Rent collected − expenses − distributed.",
        "الإيجار المحصل − المصروفات − الموزع.",
    ),
    "rent_periods.expected_yield": (
        "The yield expected for the period, in percent, as entered; blank when not entered.",
        "العائد المتوقع للفترة بالنسبة المئوية كما أُدخل، ويكون فارغاً إذا لم يُدخل.",
    ),
    "rent_periods.entitlement_start": (
        "The first day of the entitlement period entered for this rental period; blank when not entered. For "
        "reference only: the linked distribution was shared among the holders on the day it was declared.",
        "أول يوم في فترة الاستحقاق المدخلة لهذه الفترة الإيجارية، ويكون فارغاً إذا لم يُدخل. وهو للاطلاع فقط: "
        "فالتوزيع المرتبط قُسّم على الحائزين يوم إعلانه.",
    ),
    "rent_periods.entitlement_end": (
        "The last day of the entitlement period entered for this rental period; blank when not entered.",
        "آخر يوم في فترة الاستحقاق المدخلة لهذه الفترة الإيجارية، ويكون فارغاً إذا لم يُدخل.",
    ),
    "rent_periods.investors": (
        "The number of holders given a share of the distribution linked to the period, one per account; 0 when no "
        "distribution is linked.",
        "عدد الحائزين الذين خُصصت لهم حصة من التوزيع المرتبط بالفترة، واحد لكل حساب، وصفر إذا لم يُربط توزيع.",
        "Count of the payout lines of the linked distribution.",
        "عدد بنود الصرف في التوزيع المرتبط.",
    ),

    # ------------------------------------------------------------------ smart contracts
    "contracts.property": (
        "The property whose units the contract issues.",
        "العقار الذي يصدر العقد وحداته.",
    ),
    "contracts.address": (
        "The address of the contract on the blockchain.",
        "عنوان العقد على البلوكشين.",
    ),
    "contracts.network": (
        "The network the contract was deployed to, as recorded at deployment (for example bsc-testnet or "
        "bsc-mainnet).",
        "الشبكة التي نُشر عليها العقد كما سُجلت عند النشر (مثل bsc-testnet أو bsc-mainnet).",
    ),
    "contracts.chain": (
        "The numeric identifier of the network: 56 for BNB Smart Chain, 97 for its test network.",
        "المعرّف الرقمي للشبكة: 56 لشبكة BNB Smart Chain و97 لشبكتها التجريبية.",
    ),
    "contracts.deployed": (
        "When the contract was deployed, recorded once the deployment was confirmed on the blockchain.",
        "تاريخ ووقت نشر العقد، ويُسجل بعد تأكيد النشر على البلوكشين.",
    ),
    "contracts.tx": (
        "The identifier (hash) of the blockchain transaction that deployed the contract.",
        "معرّف (هاش) معاملة البلوكشين التي نشرت العقد.",
    ),
    "contracts.max_supply": (
        "The most units the contract allows to be issued (its cap, set from the property's units offered at "
        "deployment), as read at the last successful check; blank until read or when the contract has no cap.",
        "أقصى عدد من الوحدات يسمح العقد بإصداره (سقفه، المحدد من وحدات العقار المطروحة عند النشر)، كما قُرئ عند "
        "آخر فحص ناجح؛ ويكون فارغاً حتى يُقرأ أو إذا لم يكن للعقد سقف.",
    ),
    "contracts.state": (
        "The contract's state at its last successful read: active, paused, active with no pause switch (it cannot "
        "be paused), or not read yet.",
        "حالة العقد عند آخر قراءة ناجحة: نشط، أو موقوف مؤقتاً، أو نشط بلا زر إيقاف (لا يمكن إيقافه)، أو لم يُقرأ "
        "بعد.",
        "Not read yet when the contract has never been read successfully; otherwise Paused when it was paused at that "
        "read, Active (no pause switch) when it has no pause function, and Active in any other case.",
        "«لم يُقرأ بعد» إذا لم يُقرأ العقد بنجاح قط؛ وإلا «موقوف مؤقتاً» إذا كان موقوفاً عند تلك القراءة، و«نشط "
        "(بلا زر إيقاف)» إذا لم تكن له وظيفة إيقاف، و«نشط» في غير ذلك.",
    ),
    "contracts.checked": (
        "When the contract's state was last read successfully; blank until the first successful read (a failed read "
        "leaves it unchanged).",
        "تاريخ ووقت آخر قراءة ناجحة لحالة العقد، ويكون فارغاً حتى أول قراءة ناجحة (والقراءة الفاشلة لا تغيّره).",
    ),
    "contracts.check_error": (
        "The technical name of the error from the last failed attempt to read the contract (for example a connection "
        "error); blank when the last read succeeded.",
        "الاسم التقني للخطأ في آخر محاولة فاشلة لقراءة العقد (مثل خطأ في الاتصال)؛ ويكون فارغاً إذا نجحت آخر "
        "قراءة.",
    ),
    "contracts.audit_url": (
        "Link to the contract's security audit report, as entered by staff; blank when none is entered.",
        "رابط تقرير التدقيق الأمني للعقد كما أدخله الموظفون، ويكون فارغاً إذا لم يُدخل.",
    ),
    "contracts.factory": (
        "The address of the platform contract (the factory) that created this property's contract.",
        "عنوان عقد المنصة (المصنع) الذي أنشأ عقد هذا العقار.",
    ),

    # ------------------------------------------------------------------ listing requests
    "listing_requests.ref": _ref("LST", "listing request", "لطلب الإدراج"),
    "listing_requests.name": (
        "The property's name as given in the request; blank when a draft has no name yet.",
        "اسم العقار كما ورد في الطلب، ويكون فارغاً إذا لم تُسمَّ المسودة بعد.",
    ),
    "listing_requests.submitter": (
        "The e-mail of the owner or developer account that made the request.",
        "البريد الإلكتروني لحساب المالك أو المطور الذي قدّم الطلب.",
    ),
    "listing_requests.type": (
        "The type of property given in the request: residential, commercial, industrial, mixed use, hospitality or "
        "land; blank when not given.",
        "نوع العقار كما ورد في الطلب: سكني أو تجاري أو صناعي أو متعدد الاستخدامات أو ضيافة أو أرض، ويكون فارغاً "
        "إذا لم يُذكر.",
    ),
    "listing_requests.country": (
        "The country given in the request; blank when not given.",
        "الدولة كما وردت في الطلب، وتكون فارغة إذا لم تُذكر.",
    ),
    "listing_requests.city": (
        "The city given in the request; blank when not given.",
        "المدينة كما وردت في الطلب، وتكون فارغة إذا لم تُذكر.",
    ),
    "listing_requests.value": (
        "The property's value in US dollars as declared in the request; blank when not given.",
        "قيمة العقار بالدولار الأمريكي كما أُعلنت في الطلب، وتكون فارغة إذا لم تُذكر.",
    ),
    "listing_requests.status": (
        "Where the request stands: draft, submitted, under review, approved or rejected.",
        "حالة الطلب: مسودة أو مقدم أو قيد المراجعة أو معتمد أو مرفوض.",
    ),
    "listing_requests.submitted": (
        "When the request was submitted for review; blank while it is a draft.",
        "تاريخ ووقت تقديم الطلب للمراجعة، ويكون فارغاً ما دام مسودة.",
    ),
    "listing_requests.reviewed": (
        "When the request was approved or rejected; blank until then.",
        "تاريخ ووقت اعتماد الطلب أو رفضه، ويكون فارغاً حتى ذلك.",
    ),
    "listing_requests.published": (
        "The property the request was published as once approved; blank until it is published.",
        "العقار الذي نُشر به الطلب بعد اعتماده، ويكون فارغاً حتى يُنشر.",
    ),
}
