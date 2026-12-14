"""Dictionary text for the datasets in datasets/control.py (M14-C1).

The meaning of the Control Center's own records — audit trail and sensitive-access log, maker-checker
approvals, reconciliation exceptions and runs, payment-gateway notifications, the platform ledger,
platform bank accounts and statement lines, the document archive and background jobs — read from
the code that writes them (audit.py, approvals.py, reconciliation.py, gateway.py, platform_ledger.py,
bank.py, archive.py, jobs.py)."""
from __future__ import annotations


def _ref(prefix: str, what_en: str, what_ar: str) -> tuple[str, str, str, str]:
    """A record's permanent reference, built from its own identifier (refs.ref)."""
    return (
        f"The {what_en}'s permanent reference ({prefix}-…), the same on every screen, in files and in search.",
        f"المرجع الدائم {what_ar} ({prefix}-…)، وهو نفسه في كل الشاشات والملفات والبحث.",
        f"Built from the record's own identifier: {prefix}- followed by the first 12 characters of its internal ID, "
        "so it never changes.",
        f"يُبنى من المعرّف الداخلي للسجل: البادئة {prefix}- يليها أول 12 حرفاً من ذلك المعرّف، لذلك لا يتغير أبداً.",
    )


# Shared by the audit trail and the sensitive-access log (the same stored entries).
_ROLE = (
    "The Control Center role the user held when acting, shown by the role's name (a superuser counts as "
    "general manager); blank for users with no Control Center role, such as investors, and for system work.",
    "دور المستخدم في مركز التحكم وقت تنفيذ الإجراء، ويظهر باسم الدور (ويُعامَل المشرف الأعلى للنظام كمدير عام)؛ "
    "ويكون فارغاً للمستخدمين الذين لا يملكون دوراً في مركز التحكم كالمستثمرين، ولأعمال النظام.",
)
_SOURCE = (
    "Where the action came from: the Control Center, the admin panel, the platform itself (the apps clients "
    "use), or the system (scheduled and background work).",
    "مصدر الإجراء: مركز التحكم، أو لوحة الإدارة، أو المنصة نفسها (التطبيقات التي يستخدمها العملاء)، "
    "أو النظام (المهام المجدولة والأعمال الخلفية).",
)
_IP = (
    "The internet address the request came from, as seen by the platform's own server; blank for scheduled "
    "and background work, which runs outside any request, and for the changes an approved request carries out.",
    "عنوان IP الذي جاء منه الطلب كما يراه خادم المنصة؛ ويكون فارغاً للمهام المجدولة والأعمال الخلفية "
    "لأنها تجري خارج أي طلب، وللتغييرات التي ينفذها طلب معتمد.",
)
_LABEL = (
    "The record's readable name at the time of the action (for an export, the list or report exported), or "
    "its reference when the record has no readable name.",
    "الاسم المقروء للسجل وقت تنفيذ الإجراء (وفي التصدير: اسم القائمة أو التقرير المُصدَّر)، أو مرجعه إذا لم "
    "يكن للسجل اسم مقروء.",
    "The description stored with the entry, except the generic placeholder kept for a record with no readable "
    "name, which is replaced by the record's reference.",
    "الوصف المحفوظ مع القيد، إلا إذا كان العبارة العامة التي تُحفظ لسجل بلا اسم مقروء، فيُستبدل بها مرجع السجل.",
)

DATASETS = {
    "audit": (
        "One row per action in the audit trail — records created, changed or deleted (system bookkeeping and "
        "derived data excepted), approvals, document and sensitive-data views, exports and sign-ins — with who "
        "acted, on which record, when and from where. Entries can never be changed or deleted.",
        "صف لكل إجراء في سجل التدقيق — إنشاء السجلات أو تعديلها أو حذفها (عدا سجلات النظام الداخلية والبيانات "
        "المشتقة)، والاعتمادات، وعرض المستندات والبيانات الحساسة، والتصدير وتسجيل الدخول — مع من نفّذه وعلى أي "
        "سجل ومتى ومن أين. ولا يمكن تعديل القيود أو حذفها.",
    ),
    "access_log": (
        "The audit trail narrowed to sensitive access: documents viewed or downloaded (identity documents and other "
        "private files), sensitive data viewed (full bank details, a person's profile or statement), files "
        "exported or downloaded, and sign-ins.",
        "سجل التدقيق مقصوراً على الوصول الحساس: عرض المستندات أو تنزيلها (مستندات الهوية والملفات الخاصة الأخرى)، "
        "وعرض البيانات الحساسة (البيانات البنكية الكاملة، أو ملف شخص أو كشف حسابه)، وتصدير الملفات أو تنزيلها، "
        "وتسجيلات الدخول.",
    ),
    "approvals": (
        "One row per maker-checker request: a sensitive money operation (balance adjustment, manual settlement, "
        "distribution or commission approval) filed with a reason by one staff member and carried out only when a "
        "different staff member with approval rights approves it.",
        "صف لكل طلب اعتماد مزدوج: عملية مالية حساسة (تعديل رصيد، أو تسوية يدوية، أو توزيع، أو اعتماد عمولة) "
        "يقدّمها موظف مع ذكر السبب، ولا تُنفَّذ إلا عندما يعتمدها موظف آخر يملك صلاحية الاعتماد.",
    ),
    "exceptions": (
        "One row per difference found by the reconciliation checks, kept and updated by each later run that finds "
        "it again: what was expected and what was found, the amount at stake, who owns it and how it was resolved.",
        "صف لكل فرق تكتشفه فحوص المطابقة، ويبقى ويُحدَّث في كل تشغيل لاحق يجده مرة أخرى: ما كان متوقعاً وما وُجد "
        "فعلاً، والمبلغ المعني، ومن المسؤول عنه، وكيف حُل.",
    ),
    "recon_runs": (
        "One row per run of one reconciliation check (payment gateways, bank, wallet ledger, operations, "
        "certificates or on-chain holdings): when it ran, how many records it checked, how many matched and how "
        "many exceptions it found.",
        "صف لكل تشغيل لأحد فحوص المطابقة (بوابات الدفع، أو البنك، أو دفتر المحافظ، أو العمليات، أو الشهادات، "
        "أو الملكية على البلوكشين): متى جرى، وكم سجلاً فحص، وكم منها تطابق، وكم استثناءً وجد.",
    ),
    "gateway_events": (
        "One row per notification a payment gateway (Stripe or NOWPayments) sent to the platform, stored before it "
        "is acted on: the event, amount and status it reports, whether its signature was valid, and whether it was "
        "a duplicate, a refund or processed.",
        "صف لكل إشعار أرسلته بوابة دفع (Stripe أو NOWPayments) إلى المنصة، ويُحفظ قبل التصرف بناءً عليه: الحدث "
        "والمبلغ والحالة التي يذكرها، وهل كان توقيعه صحيحاً، وهل كان مكرراً أو استرجاعاً، وهل تمت معالجته.",
    ),
    "platform_ledger": (
        "One row per entry in the platform's three books — revenue and fees, client money, and amounts allocated "
        "to parties — derived from the source records and dated when the event happened, never when a record was "
        "edited, so a later edit does not move an entry into another period.",
        "صف لكل قيد في دفاتر المنصة الثلاثة — الإيرادات والرسوم، وأموال العملاء، والمبالغ المخصصة للأطراف — "
        "مستخرج من السجلات المصدر ومؤرخ بوقت وقوع الحدث لا بوقت تعديل السجل، فلا ينقل التعديل اللاحق القيد إلى "
        "فترة أخرى.",
    ),
    "platform_accounts": (
        "One row per bank account the platform holds: bank, holder, masked account number, currency, purpose, and "
        "whether it is the default account for bank top-ups or for payouts.",
        "صف لكل حساب بنكي تملكه المنصة: البنك وصاحب الحساب ورقم الحساب مقنّعاً والعملة والغرض، وهل هو الحساب "
        "الافتراضي للإيداعات البنكية أو للمدفوعات.",
    ),
    "statement_lines": (
        "One row per line imported from a platform bank account's statement, with the platform record it was "
        "matched to — a bank top-up, a client's or liquidity provider's withdrawal, or a gateway payout.",
        "صف لكل حركة مستوردة من كشف حساب بنكي للمنصة، مع سجل المنصة الذي طوبقت معه: إيداع بنكي، أو سحب لعميل "
        "أو لمزود سيولة، أو تحويل من بوابة دفع.",
    ),
    "documents": (
        "One row per identity or verification document a party submitted — through Sumsub or uploaded on the "
        "platform — with its type, review status and version, and whether a copy is kept in Capimax's own archive.",
        "صف لكل مستند هوية أو تحقق قدّمه أحد الأطراف — عبر Sumsub أو بالرفع على المنصة — مع نوعه وحالة مراجعته "
        "وإصداره، وهل توجد نسخة منه محفوظة في أرشيف كابيماكس.",
    ),
    "jobs": (
        "One row per background job — an export file, a scheduled report, a snapshot, a reconciliation, the daily "
        "data-quality check, document archiving or a funding pack — with who it was run for, its progress, its "
        "result and any error.",
        "صف لكل مهمة خلفية — ملف تصدير، أو تقرير مجدول، أو لقطة، أو مطابقة، أو فحص جودة البيانات اليومي، أو أرشفة "
        "مستندات، أو حزمة تمويل — مع من نُفّذت لأجله، ومدى تقدمها، ونتيجتها، وأي خطأ وقع.",
    ),
}

FIELDS = {
    # ------------------------------------------------------------------ audit trail
    "audit.at": (
        "When the action took place (date and time, UTC); a change and its entry are saved together, so a change "
        "that did not go through leaves no entry.",
        "وقت تنفيذ الإجراء (التاريخ والوقت بتوقيت UTC)؛ ويُحفظ التغيير وقيده معاً، فالتغيير الذي لم يكتمل لا يترك "
        "قيداً.",
    ),
    "audit.actor": (
        "The e-mail of the user who acted, kept even if the account is later deleted; System for work done outside any user's request (scheduled jobs), Not signed in for a request by someone not signed in.",
        "البريد الإلكتروني للمستخدم الذي نفّذ الإجراء، ويبقى محفوظاً حتى لو حُذف الحساب لاحقاً؛ «النظام» للعمل الذي يجري خارج طلب أي مستخدم (كالمهام المجدولة)، و«غير مسجّل الدخول» لطلب من شخص لم يسجّل دخوله.",
    ),
    "audit.role": _ROLE,
    "audit.action": (
        "What was done: a record created, changed or deleted; an approval requested, approved or rejected (Execution failed marks an approved request whose execution then failed); a document viewed or downloaded; sensitive data viewed; a file exported; or a sign-in.",
        "ما الذي تم: إنشاء سجل أو تعديله أو حذفه، أو طلب اعتماد أو اعتماده أو رفضه («تعذّر التنفيذ» لطلب اعتُمد ثم فشل تنفيذه)، أو عرض مستند أو تنزيله، أو عرض بيانات حساسة، أو تصدير ملف، أو تسجيل دخول.",
    ),
    "audit.target_type": (
        "The kind of record acted on (a withdrawal, a purchase, a staff role…) or, for a view or an export, what "
        "was opened (a report, a dashboard, a data list), named in the reader's language.",
        "نوع السجل الذي نُفّذ عليه الإجراء (سحب، أو عملية شراء، أو دور موظف…)، أو ما تم فتحه في حالات العرض "
        "والتصدير (تقرير، أو لوحة مؤشرات، أو قائمة بيانات)، ويظهر بلغة القارئ.",
    ),
    "audit.target": (
        "The permanent reference of the record acted on (for example WD-… for a withdrawal), the same one used on "
        "every screen and in search; blank when the action concerns no single stored record, or for a file opened "
        "through the admin panel.",
        "المرجع الدائم للسجل الذي نُفّذ عليه الإجراء (مثل WD-… لعملية السحب)، وهو المرجع نفسه المستخدم في كل "
        "الشاشات وفي البحث؛ ويكون فارغاً عندما لا يتعلق الإجراء بسجل محفوظ واحد، أو لملف فُتح من لوحة الإدارة.",
    ),
    "audit.label": _LABEL,
    "audit.source": _SOURCE,
    "audit.ip": _IP,
    # ------------------------------------------------------------------ sensitive access & exports
    "access_log.at": (
        "When the document was opened, the data viewed, the file exported or downloaded, or the user signed in "
        "(date and time, UTC).",
        "وقت فتح المستند أو عرض البيانات أو تصدير الملف أو تنزيله أو تسجيل الدخول (التاريخ والوقت بتوقيت UTC).",
    ),
    "access_log.actor": (
        'The e-mail of the user who viewed, downloaded, exported or signed in, kept even if the account is later '
        'deleted; "system" when no user was recorded.',
        "البريد الإلكتروني للمستخدم الذي عرض أو نزّل أو صدّر أو سجّل الدخول، ويبقى محفوظاً حتى لو حُذف الحساب "
        "لاحقاً؛ وتظهر القيمة system إذا لم يُسجَّل مستخدم.",
    ),
    "access_log.role": _ROLE,
    "access_log.action": (
        "What was done: a document viewed or downloaded (an identity document or another private file), sensitive "
        "data viewed (full bank details, a person's profile or statement), a file exported or downloaded, or a "
        "sign-in.",
        "ما الذي تم: عرض مستند أو تنزيله (مستند هوية أو ملف خاص آخر)، أو عرض بيانات حساسة (البيانات البنكية "
        "الكاملة، أو ملف شخص أو كشف حسابه)، أو تصدير ملف أو تنزيله، أو تسجيل دخول.",
    ),
    "access_log.target_type": (
        "What was accessed: the kind of record (an archived document, a platform bank account, a user account…) "
        "or, for an export, what was exported (a data list, a report, a dashboard), named in the reader's language.",
        "ما تم الوصول إليه: نوع السجل (مستند مؤرشف، أو حساب بنكي للمنصة، أو حساب مستخدم…)، أو ما تم تصديره في "
        "حالة التصدير (قائمة بيانات، أو تقرير، أو لوحة مؤشرات)، ويظهر بلغة القارئ.",
    ),
    "access_log.target": (
        "The permanent reference of the document, account, file or other record accessed (for a sign-in, the "
        "account that signed in); blank when no single stored record is concerned, such as a list exported, or for "
        "a file opened through the admin panel.",
        "المرجع الدائم للمستند أو الحساب أو الملف أو السجل الذي تم الوصول إليه (وفي تسجيل الدخول: الحساب الذي "
        "سجّل الدخول)؛ ويكون فارغاً عندما لا يتعلق الوصول بسجل محفوظ واحد، كتصدير قائمة، أو لملف فُتح من لوحة "
        "الإدارة.",
    ),
    "access_log.label": _LABEL,
    "access_log.source": _SOURCE,
    "access_log.ip": _IP,
    "access_log.detail": (
        "What exactly was accessed — for a file its format, rows, filters and period, for a document its owner "
        "and type, for bank details the fields shown — with each value the reader's role may not see masked.",
        "تفاصيل ما تم الوصول إليه — للملف صيغته وعدد صفوفه وفلاتره وفترته، وللمستند صاحبه ونوعه، وللبيانات "
        "البنكية الحقول التي عُرضت — مع إخفاء كل قيمة لا يسمح دور القارئ برؤيتها.",
        "The details stored with the entry when the access was recorded; each value inside is checked against its "
        "own data category (figures, bank data, identity documents) and masked for a role that does not see that "
        "category in full.",
        "التفاصيل المحفوظة مع القيد عند تسجيل الوصول؛ وتُفحص كل قيمة فيها حسب فئة بياناتها (الأرقام، أو البيانات "
        "البنكية، أو مستندات الهوية) وتُخفى عن الدور الذي لا يرى تلك الفئة كاملة.",
    ),
    # ------------------------------------------------------------------ approval requests
    "approvals.ref": _ref("APR", "approval request", "لطلب الاعتماد"),
    "approvals.date": (
        "When the request was filed by its maker; nothing changes until it is approved.",
        "وقت تقديم الطلب من مقدمه؛ ولا يتغير شيء قبل اعتماده.",
    ),
    "approvals.kind": (
        "Requested operation: a manual settlement (a bank top-up approved or rejected, a client's or provider's "
        "withdrawal paid or failed, a transfer cancelled, an estate claim approved), a balance adjustment, "
        "distribution, or commission approval or payout.",
        "العملية المطلوبة: تسوية يدوية (اعتماد إيداع بنكي أو رفضه، أو صرف سحب لعميل أو مزود سيولة أو تسجيله "
        "فاشلاً، أو إلغاء تحويل، أو اعتماد مطالبة تركة)، أو تعديل رصيد، أو توزيع، أو اعتماد عمولات أو تسجيل دفعها.",
    ),
    "approvals.target": (
        "The reference of the record the request acts on — the deposit, withdrawal, transfer, estate claim, client "
        "account, property or commission; blank when the request covers several commissions.",
        "مرجع السجل الذي يعمل عليه الطلب — الإيداع، أو السحب، أو التحويل، أو مطالبة التركة، أو حساب العميل، أو "
        "العقار، أو العمولة؛ ويكون فارغاً إذا شمل الطلب عدة عمولات.",
    ),
    "approvals.label": (
        "The readable name of that record when the request was filed; blank when the request covers several "
        "commissions.",
        "الاسم المقروء لذلك السجل وقت تقديم الطلب؛ ويكون فارغاً إذا شمل الطلب عدة عمولات.",
    ),
    "approvals.amount": (
        "The amount the request moves, in US dollars: the credit or debit of a balance adjustment, or the pool of "
        "a distribution; blank for settlement and commission requests, whose amounts sit on the records they act on.",
        "المبلغ الذي يحرّكه الطلب بالدولار الأمريكي: مبلغ الإضافة أو الخصم في تعديل الرصيد، أو إجمالي مبلغ "
        "التوزيع؛ ويكون فارغاً لطلبات التسوية والعمولات لأن مبالغها مسجلة في السجلات التي تعمل عليها.",
        "Read from the instructions stored with the request: the adjustment amount, else the distribution pool.",
        "يُقرأ من التعليمات المحفوظة مع الطلب: مبلغ التعديل، وإلا فإجمالي مبلغ التوزيع.",
    ),
    "approvals.maker": (
        "The e-mail of the staff member who filed the request; that person can never approve it.",
        "البريد الإلكتروني للموظف الذي قدّم الطلب، ولا يمكنه هو نفسه اعتماده.",
    ),
    "approvals.reason": (
        "Why the request was filed, as written by its maker (required).",
        "سبب تقديم الطلب كما كتبه مقدمه (إلزامي).",
    ),
    "approvals.status": (
        "Pending approval, approved & executed, rejected, approved — execution failed (nothing was changed and the "
        "error is kept), or cancelled by its maker.",
        "قيد الانتظار (بانتظار الاعتماد)، أو معتمد (اعتُمد ونُفّذ)، أو مرفوض، أو فشل (اعتُمد وتعذّر تنفيذه فلم "
        "يتغير شيء وحُفظ الخطأ)، أو ملغي (ألغاه مقدمه).",
    ),
    "approvals.checker": (
        "The e-mail of the staff member who approved or rejected the request, always someone other than its maker; "
        "blank while it is pending or after its maker cancelled it.",
        "البريد الإلكتروني للموظف الذي اعتمد الطلب أو رفضه، وهو دائماً شخص غير مقدمه؛ ويكون فارغاً ما دام الطلب "
        "قيد الانتظار أو بعد أن ألغاه مقدمه.",
    ),
    "approvals.decided": (
        "When the request was approved, rejected or cancelled; blank while it is pending.",
        "وقت اعتماد الطلب أو رفضه أو إلغائه؛ ويكون فارغاً ما دام قيد الانتظار.",
    ),
    "approvals.note": (
        "The note written by the staff member who decided: required when rejecting, optional when approving; blank "
        "while the request is pending or after a cancellation.",
        "الملاحظة التي كتبها صاحب القرار: إلزامية عند الرفض واختيارية عند الاعتماد؛ وتكون فارغة ما دام الطلب قيد "
        "الانتظار أو بعد إلغائه.",
    ),
    # ------------------------------------------------------------------ exceptions
    "exceptions.ref": _ref("EXC", "exception", "للاستثناء"),
    "exceptions.detected": (
        "When a reconciliation run first found the difference; a later run that finds it again updates the same "
        "exception and keeps this date.",
        "وقت اكتشاف الفرق لأول مرة في أحد تشغيلات المطابقة؛ والتشغيل اللاحق الذي يجده مرة أخرى يحدّث الاستثناء "
        "نفسه ويُبقي هذا التاريخ.",
    ),
    "exceptions.kind": (
        "The type of difference, such as a confirmed payment not linked to a purchase, an amount mismatch, an "
        "overdue installment, a wallet balance that differs from its entries, an ownership difference or an "
        "unmatched bank line.",
        "نوع الفرق، مثل دفعة مؤكدة غير مربوطة بعملية شراء، أو اختلاف في المبلغ، أو قسط متأخر، أو رصيد محفظة "
        "يختلف عن قيودها، أو فرق في الملكية، أو حركة بنكية غير مطابقة.",
    ),
    "exceptions.subject": (
        "The reference of the record the difference is about (a payment, gateway notification, withdrawal, "
        "installment, wallet, bank line, contract…), which opens it; blank when there is none.",
        "مرجع السجل الذي يخصه الفرق (دفعة، أو إشعار من بوابة دفع، أو سحب، أو قسط، أو محفظة، أو حركة بنكية، أو "
        "عقد…)، ويُفتح منه السجل؛ ويكون فارغاً إذا لم يوجد سجل.",
    ),
    "exceptions.party": (
        "The e-mail of the account the difference concerns — the payer, wallet owner, investor, seller or sender; "
        "blank when it concerns none, as for an unmatched bank line or a difference on a whole contract.",
        "البريد الإلكتروني للحساب الذي يخصه الفرق — الدافع، أو صاحب المحفظة، أو المستثمر، أو البائع، أو المرسل؛ "
        "ويكون فارغاً إذا لم يخص الفرق حساباً، كالحركة البنكية غير المطابقة أو الفرق على مستوى العقد كله.",
    ),
    "exceptions.property": (
        "The property the difference concerns, by name; blank when it concerns none.",
        "العقار الذي يخصه الفرق باسمه؛ ويكون فارغاً إذا لم يخص عقاراً.",
    ),
    "exceptions.amount": (
        "The money at stake in US dollars: the gap itself for an amount or balance difference, otherwise the "
        "record's amount (for an unmatched bank line, its amount without its sign — converted at the rate kept for "
        "its booking day when the account is in another currency, blank when no rate is kept); blank for a "
        "difference in units.",
        "المبلغ المعني بالدولار الأمريكي: قيمة الفرق نفسه في فروق المبالغ والأرصدة، وإلا فمبلغ السجل (وللحركة "
        "البنكية غير المطابقة مبلغها دون إشارة — محوَّلاً بسعر يوم قيدها إن كان الحساب بعملة أخرى، وفارغاً إن لم "
        "يُحفظ سعر)؛ ويكون فارغاً للفروق في عدد الوحدات.",
    ),
    "exceptions.expected": (
        "What the check expected to find (for example the amount due, a date to be paid by, or the balance the "
        "entries add up to), stored in English and shown in the reader's language.",
        "ما توقّع الفحص أن يجده (مثل المبلغ المستحق، أو تاريخ السداد المطلوب، أو الرصيد الذي تصل إليه القيود)، "
        "ويُحفظ بالإنجليزية ويُعرض بلغة القارئ.",
    ),
    "exceptions.actual": (
        "What the check actually found (for example the amount received, the days overdue or the units on the "
        "blockchain), stored in English and shown in the reader's language.",
        "ما وجده الفحص فعلاً (مثل المبلغ المستلم، أو عدد أيام التأخير، أو الوحدات على البلوكشين)، ويُحفظ "
        "بالإنجليزية ويُعرض بلغة القارئ.",
    ),
    "exceptions.status": (
        "Where the exception stands: open, in progress (assigned or started), resolved or dismissed; a resolved "
        "exception that a later run finds again is reopened automatically, except a failed transfer.",
        "وضع الاستثناء: مفتوح، أو قيد المعالجة (أُسند أو بُدئ العمل عليه)، أو محلول، أو مستبعد؛ والاستثناء "
        "المحلول الذي يجده تشغيل لاحق مرة أخرى يُعاد فتحه تلقائياً، عدا التحويل الفاشل.",
    ),
    "exceptions.assignee": (
        "The e-mail of the staff member who owns the exception and works on it; blank while no one is assigned.",
        "البريد الإلكتروني للموظف المسؤول عن الاستثناء والذي يعمل على معالجته؛ ويكون فارغاً ما دام لم يُسند "
        "إلى أحد.",
    ),
    "exceptions.still_present": (
        "Yes while the latest run of its check still finds the difference, No once a run no longer finds it, "
        "whatever its status; a record that run could not read keeps its earlier answer.",
        "نعم ما دام آخر تشغيل لفحصه يجد الفرق، ولا عندما لم يعد التشغيل يجده أياً كانت حالته؛ والسجل الذي "
        "تعذّرت قراءته في ذلك التشغيل يحتفظ بإجابته السابقة.",
    ),
    "exceptions.action": (
        "Notes on what staff did about the exception, each line stamped with its date, time and author's e-mail; "
        "blank until a note is added.",
        "ملاحظات بما قام به الموظفون حيال الاستثناء، وكل سطر مختوم بتاريخه ووقته وبريد كاتبه؛ ويكون فارغاً حتى "
        "تُضاف ملاحظة.",
    ),
    "exceptions.resolution": (
        "What was done, or why the exception was dismissed, as written by the staff member who closed it; blank "
        "until it is resolved or dismissed (a reopened exception keeps its earlier text).",
        "ما تم عمله أو سبب استبعاد الاستثناء كما كتبه الموظف الذي أغلقه؛ ويكون فارغاً حتى يُحل أو يُستبعد "
        "(والاستثناء المعاد فتحه يحتفظ بنصه السابق).",
    ),
    "exceptions.resolved": (
        "When the exception was resolved or dismissed; blank while it is open or in progress, and cleared when it "
        "is reopened.",
        "وقت حل الاستثناء أو استبعاده؛ ويكون فارغاً ما دام مفتوحاً أو قيد المعالجة، ويُمسح عند إعادة فتحه.",
    ),
    "exceptions.resolved_by": (
        "The e-mail of the staff member who resolved or dismissed the exception; blank until then, and cleared when it is reopened — by staff or by a later run that finds it again (who resolved it before stays in the audit trail).",
        "البريد الإلكتروني للموظف الذي حل الاستثناء أو استبعده؛ فارغ حتى ذلك، ويُمسح عند إعادة فتحه — بيد الموظفين أو بتشغيل لاحق يجده مجدداً (ويبقى من حلّه سابقاً في سجل التدقيق).",
    ),
    "exceptions.age_days": (
        "How many whole days the exception has been open: from its detection to its resolution or dismissal, or "
        "to now while it is not closed.",
        "عدد الأيام الكاملة التي ظل فيها الاستثناء قائماً: من اكتشافه حتى حله أو استبعاده، أو حتى الآن ما دام "
        "لم يُغلق.",
        "Resolution (or dismissal) time minus detection time, in whole days; the current time is used while the "
        "exception is not closed.",
        "وقت الحل أو الاستبعاد ناقص وقت الاكتشاف بالأيام الكاملة؛ ويُستخدم الوقت الحالي ما دام الاستثناء لم يُغلق.",
    ),
    # ------------------------------------------------------------------ reconciliation runs
    "recon_runs.started": (
        "When the run started (the nightly runs start after 02:00 UTC).",
        "وقت بدء التشغيل (وتبدأ التشغيلات الليلية بعد الساعة 02:00 بتوقيت UTC).",
    ),
    "recon_runs.kind": (
        "Which check the run carried out: payment gateways, bank, wallet ledger, operations, certificates or "
        "on-chain holdings.",
        "الفحص الذي أجراه التشغيل: بوابات الدفع، أو البنك، أو دفتر المحافظ، أو العمليات، أو الشهادات، أو الملكية "
        "على البلوكشين.",
    ),
    "recon_runs.checked": (
        "How many records the run examined, test records included; a record it could not read (for example when "
        "the blockchain could not be reached) is not counted.",
        "عدد السجلات التي فحصها التشغيل، بما فيها السجلات التجريبية؛ ولا يُحسب السجل الذي تعذّرت قراءته (مثلاً "
        "عند تعذّر الوصول إلى البلوكشين).",
    ),
    "recon_runs.matched": (
        "How many of the records checked showed no difference: the records checked less the exceptions found, "
        "never below zero.",
        "عدد السجلات المفحوصة التي لم يظهر فيها فرق: السجلات المفحوصة ناقص الاستثناءات المكتشفة، ولا يقل عن صفر.",
    ),
    "recon_runs.exceptions": (
        "How many differences the run found, new ones and ones still present, test records' included; each is "
        "kept in the exceptions list.",
        "عدد الفروق التي وجدها التشغيل، الجديدة منها والقائمة من قبل، بما فيها فروق السجلات التجريبية؛ وكل منها "
        "محفوظ في قائمة الاستثناءات.",
    ),
    "recon_runs.finished": (
        "When the run finished; blank while it is still running or if it stopped before finishing.",
        "وقت انتهاء التشغيل؛ ويكون فارغاً ما دام التشغيل جارياً أو إذا توقف قبل أن يكتمل.",
    ),
    "recon_runs.by": (
        'The e-mail of the staff member who started the run on demand, or "schedule" for the nightly run (also '
        'shown if that staff account was later deleted).',
        "البريد الإلكتروني للموظف الذي بدأ التشغيل عند الطلب، أو القيمة schedule للتشغيل الليلي التلقائي (وتظهر "
        "أيضاً إذا حُذف حساب ذلك الموظف لاحقاً).",
        'The e-mail of the staff account recorded as starting the run, or "schedule" when none is recorded.',
        "البريد الإلكتروني لحساب الموظف المسجَّل كمن بدأ التشغيل، أو القيمة schedule إذا لم يُسجَّل حساب.",
    ),
    # ------------------------------------------------------------------ payment gateway events
    "gateway_events.received": (
        "When the notification reached the platform; it is stored at that moment, before the platform acts on it.",
        "وقت وصول الإشعار إلى المنصة، ويُحفظ في تلك اللحظة قبل أن تتصرف المنصة بناءً عليه.",
    ),
    "gateway_events.provider": (
        "The payment gateway that sent the notification: Stripe (cards) or NOWPayments (crypto).",
        "بوابة الدفع التي أرسلت الإشعار: Stripe (البطاقات) أو NOWPayments (العملات الرقمية).",
    ),
    "gateway_events.type": (
        "The event reported: Stripe's own event name (for example a payment succeeded or a charge refunded), or "
        'for NOWPayments "payment." followed by the status it reports; blank for a delivery whose signature did not '
        "verify.",
        "الحدث الذي يبلّغ عنه الإشعار: اسم الحدث كما يرد من Stripe (مثل نجاح دفعة أو استرداد مبلغ)، أو في "
        "NOWPayments العبارة payment. متبوعة بحالة الدفعة التي يذكرها؛ ويكون فارغاً للإشعار الذي لم يتحقق توقيعه.",
    ),
    "gateway_events.external": (
        "The gateway's own reference for the payment (Stripe's payment intent or NOWPayments' payment ID), used to "
        "match it to the platform's payment; blank when the notification gives none.",
        "مرجع البوابة الخاص بالدفعة (معرّف نية الدفع في Stripe أو معرّف الدفعة في NOWPayments)، ويُستخدم "
        "لمطابقتها مع دفعة المنصة؛ ويكون فارغاً إذا لم يتضمنه الإشعار.",
    ),
    "gateway_events.payment": (
        "The platform payment the notification belongs to, by its reference; blank when it could not be matched "
        "to a payment.",
        "دفعة المنصة التي يخصها الإشعار بمرجعها؛ ويكون فارغاً إذا تعذّرت مطابقته مع دفعة.",
        "The reference of the payment linked when the notification arrived: matched by Stripe's payment intent, or "
        "by NOWPayments' payment ID, else its order number.",
        "مرجع الدفعة التي رُبط بها الإشعار عند وصوله: بالمطابقة مع نية الدفع في Stripe، أو مع معرّف الدفعة في "
        "NOWPayments وإلا فرقم الطلب.",
    ),
    "gateway_events.amount": (
        "The amount reported, in the currency in the Currency column: for Stripe the amount received, else "
        "refunded, else the payment's or dispute's amount; for NOWPayments the coins actually paid (or due, before "
        "any payment); blank when not given.",
        "المبلغ الذي يذكره الإشعار بالعملة الظاهرة في عمود العملة: في Stripe المبلغ المستلم، وإلا المسترد، وإلا "
        "مبلغ الدفعة أو النزاع؛ وفي NOWPayments كمية العملة الرقمية المدفوعة فعلاً (أو المطلوبة قبل أي دفع)؛ ويكون "
        "فارغاً إذا لم يُذكر.",
    ),
    "gateway_events.currency": (
        "The currency of that amount as the gateway reports it: the charge currency for Stripe, the coin paid "
        "with for NOWPayments; blank when not given.",
        "عملة ذلك المبلغ كما تذكرها البوابة: عملة الخصم في Stripe، والعملة الرقمية المدفوع بها في NOWPayments؛ "
        "ويكون فارغاً إذا لم تُذكر.",
    ),
    "gateway_events.status": (
        "The payment's status as the gateway reports it in this notification, in the gateway's own words; blank "
        "for a delivery whose signature did not verify.",
        "حالة الدفعة كما تذكرها البوابة في هذا الإشعار، كما ترد منها دون ترجمة؛ ويكون فارغاً للإشعار الذي لم "
        "يتحقق توقيعه.",
    ),
    "gateway_events.signature": (
        "Yes when the notification's signature proved it came from the gateway; No for a delivery that failed the "
        "check, which is kept only for security review and never acted on.",
        "نعم عندما يثبت توقيع الإشعار أنه صادر من البوابة؛ ولا للإشعار الذي لم يجتز التحقق، ويُحفظ لمراجعة "
        "الأمان فقط ولا يُتصرف بناءً عليه.",
    ),
    "gateway_events.duplicate": (
        "Yes when the same notification had already been received — the same Stripe event again, or NOWPayments "
        "reporting the same status of the same payment again.",
        "نعم عندما يكون الإشعار نفسه قد وصل من قبل — حدث Stripe نفسه مرة أخرى، أو إبلاغ NOWPayments بالحالة "
        "نفسها للدفعة نفسها مرة أخرى.",
    ),
    "gateway_events.reversal": (
        "Yes when the notification takes money back after it was received: a Stripe refund or dispute, the "
        "cancellation of a payment that had succeeded, or a full or partial NOWPayments refund.",
        "نعم عندما يسترد الإشعار مالاً بعد استلامه: استرداد أو نزاع في Stripe، أو إلغاء دفعة كانت قد نجحت، أو "
        "استرداد كلي أو جزئي في NOWPayments.",
    ),
    "gateway_events.handled": (
        "Yes when the platform acted on the notification without error; No when processing failed, the signature "
        "did not verify, no payment ID was given, or it is a Stripe refund or dispute left for manual review.",
        "نعم عندما تصرفت المنصة بناءً على الإشعار دون خطأ؛ ولا عندما تفشل المعالجة، أو لا يتحقق التوقيع، أو لا "
        "يتضمن معرّف الدفعة، أو يكون استرداداً أو نزاعاً في Stripe متروكاً للمراجعة اليدوية.",
    ),
    "gateway_events.error": (
        "Why the notification was not processed: the error raised, an invalid signature, a missing payment ID, or "
        "a refund or dispute that needs manual review; blank when it was processed.",
        "سبب عدم معالجة الإشعار: الخطأ الذي وقع، أو توقيع غير صحيح، أو غياب معرّف الدفعة، أو استرداد أو نزاع "
        "يحتاج إلى مراجعة يدوية؛ ويكون فارغاً إذا تمت المعالجة.",
    ),
    # ------------------------------------------------------------------ platform ledger
    "platform_ledger.date": (
        "When the underlying event happened (paid, credited, delivered or completed), never when a record was last "
        "edited, so a later edit never moves an entry into another period.",
        "وقت وقوع الحدث الأصلي (الدفع أو الإضافة إلى المحفظة أو التسليم أو الإتمام)، وليس وقت آخر تعديل لأي "
        "سجل، فلا ينقل أي تعديل لاحق القيد إلى فترة أخرى.",
    ),
    "platform_ledger.book": (
        "Which of the three books the entry is in: platform revenue and fees, client money (the cash clients hold "
        "on the platform), or party payables (amounts allocated to owners, developers, brokers and investors).",
        "الدفتر الذي ينتمي إليه القيد من الدفاتر الثلاثة: إيرادات المنصة ورسومها، أو أموال العملاء (النقد الذي "
        "يملكه العملاء على المنصة)، أو المستحقات للأطراف (المبالغ المخصصة للملاك والمطورين والوسطاء والمستثمرين).",
    ),
    "platform_ledger.category": (
        "What the entry is within its book: a fee by type, client money deposited, withdrawn or paid for units, a "
        "fee taken from client money, a gateway refund, a sum payable to an owner, developer or broker, or a "
        "distribution.",
        "طبيعة القيد داخل دفتره: رسوم حسب نوعها، أو أموال عملاء مودعة أو مسحوبة أو مدفوعة ثمناً للوحدات، أو رسوم "
        "مقتطعة من أموال العملاء، أو استرداد عبر بوابة الدفع، أو مبلغ مستحق لمالك أو مطور أو وسيط، أو توزيع.",
    ),
    "platform_ledger.amount": (
        "The entry's amount in US dollars, signed: positive when money enters the book, negative when it leaves; "
        "totals are shown only within one book.",
        "مبلغ القيد بالدولار الأمريكي بإشارته: موجب عند دخول المال إلى الدفتر وسالب عند خروجه منه؛ ولا يظهر "
        "الإجمالي إلا داخل دفتر واحد.",
    ),
    "platform_ledger.currency": (
        "The currency the money was originally paid in — the coin for a crypto payment, the charge currency for a "
        "card payment — and US dollars for entries booked in dollars from the start.",
        "العملة التي دُفع بها المال أصلاً — العملة الرقمية في الدفع الرقمي، وعملة الخصم في الدفع بالبطاقة — "
        "والدولار الأمريكي للقيود المسجلة بالدولار من البداية.",
    ),
    "platform_ledger.original": (
        "The amount in the original currency, on entries from a gateway payment (for crypto, the coins matching the "
        "dollar amount); blank on entries booked in US dollars from the start.",
        "المبلغ بالعملة الأصلية في القيود الناتجة عن دفعة عبر بوابة الدفع (وفي الدفع الرقمي كمية العملة المقابلة "
        "للمبلغ بالدولار)؛ ويكون فارغاً في القيود المسجلة بالدولار الأمريكي من البداية.",
    ),
    "platform_ledger.fx_rate": (
        "The exchange rate applied to a gateway payment, in US dollars per unit of the original currency (1 for "
        "dollars; for crypto, the gateway's quote when the payment was opened); blank on other entries.",
        "سعر الصرف المطبق على دفعة عبر بوابة الدفع بالدولار الأمريكي لكل وحدة من العملة الأصلية (1 للدولار، "
        "وفي الدفع الرقمي سعر البوابة عند فتح الدفعة)؛ ويكون فارغاً في القيود الأخرى.",
    ),
    "platform_ledger.fx_date": (
        "The date of that exchange rate (for crypto, the day the payment was opened); blank on entries with no rate.",
        "تاريخ سعر الصرف ذلك (وفي الدفع الرقمي يوم فتح الدفعة)؛ ويكون فارغاً في القيود التي لا سعر صرف لها.",
    ),
    "platform_ledger.source": (
        "The reference of the record the entry comes from — a purchase, installment, payment, withdrawal, deposit, "
        "market deal, transfer, wallet entry, refund notification, commission or distribution.",
        "مرجع السجل الذي نتج عنه القيد — عملية شراء، أو قسط، أو دفعة، أو سحب، أو إيداع، أو صفقة في السوق، أو "
        "تحويل، أو حركة محفظة، أو إشعار استرداد، أو عمولة، أو توزيع.",
    ),
    "platform_ledger.source_type": (
        "The kind of record the entry comes from: a purchase, payment, installment, withdrawal, wallet entry, broker commission, distribution or market deal.",
        "نوع السجل الذي نتج عنه القيد: عملية شراء، أو دفعة، أو قسط، أو سحب، أو قيد محفظة، أو عمولة وسيط، أو توزيع، أو صفقة سوق.",
    ),
    "platform_ledger.party": (
        "The e-mail of the client or party the entry concerns — the buyer, payer, seller, depositor, withdrawer or "
        "sender, or the owner, developer or broker credited; blank on a distribution's total.",
        "البريد الإلكتروني للعميل أو الطرف الذي يخصه القيد — المشتري، أو الدافع، أو البائع، أو المودع، أو الساحب، "
        "أو المرسل، أو المالك أو المطور أو الوسيط الذي أُضيف المبلغ إلى رصيده؛ ويكون فارغاً في إجمالي التوزيع.",
    ),
    "platform_ledger.property": (
        "The property the entry relates to, by name; blank for entries tied to no property, such as top-ups and "
        "withdrawals.",
        "العقار الذي يتعلق به القيد باسمه؛ ويكون فارغاً للقيود غير المرتبطة بعقار، كالإيداعات والسحوبات.",
    ),
    "platform_ledger.entity": (
        "The legal entity the entry belongs to: the property's own entity when it has one, else the entity holding "
        "the platform bank account the money went through, else the platform's operating entity; blank if none is set.",
        "الكيان القانوني الذي ينتمي إليه القيد: كيان العقار نفسه إن وجد، وإلا الكيان صاحب الحساب البنكي للمنصة "
        "الذي مر به المال، وإلا الكيان التشغيلي للمنصة؛ ويكون فارغاً إذا لم يُحدَّد أي منها.",
    ),
    "platform_ledger.country": (
        "The property's country, else the country of the platform bank account the money went through; blank when "
        "neither is known.",
        "دولة العقار، وإلا دولة الحساب البنكي للمنصة الذي مر به المال؛ ويكون فارغاً إذا لم تُعرف أي منهما.",
    ),
    "platform_ledger.memo": (
        "A short description the system writes when it books the entry (for example the units behind a purchase "
        "fee, or a withdrawal's reference), in English.",
        "وصف قصير يكتبه النظام عند تسجيل القيد (مثل الوحدات التي تخص رسوم الشراء، أو مرجع السحب)، ويُكتب "
        "بالإنجليزية.",
    ),
    # ------------------------------------------------------------------ platform bank accounts
    "platform_accounts.code": (
        "The account's short unique code, given when it was added or made from its name (lower-case letters, "
        "digits and hyphens).",
        "الرمز المختصر الفريد للحساب، يُحدَّد عند إضافته أو يُنشأ من اسمه (حروف لاتينية صغيرة وأرقام وشرطات).",
    ),
    "platform_accounts.label": (
        "The account's name as staff entered it, used to pick it everywhere (for example the bank and currency of "
        "a client-money account).",
        "اسم الحساب كما أدخله الموظفون، ويُستخدم لاختياره في كل مكان (مثل البنك وعملة حساب أموال العملاء).",
    ),
    "platform_accounts.entity": (
        "The legal entity that holds the account; ledger entries for money that went through it are booked to this "
        "entity when their property has none of its own.",
        "الكيان القانوني صاحب الحساب؛ وتُسجَّل قيود الدفتر الخاصة بالأموال التي مرت به لهذا الكيان إذا لم يكن "
        "لعقارها كيان خاص به.",
    ),
    "platform_accounts.bank": (
        "The name of the bank where the account is held.",
        "اسم البنك الذي يوجد فيه الحساب.",
    ),
    "platform_accounts.holder": (
        "The account holder's name as registered at the bank.",
        "اسم صاحب الحساب كما هو مسجل لدى البنك.",
    ),
    "platform_accounts.number": (
        "The account number with only its last four digits shown; the full number is kept encrypted and revealed "
        "only on request to a role with full bank access, each time recorded in the audit trail.",
        "رقم الحساب ولا يظهر منه إلا آخر أربعة أرقام؛ ويُحفظ الرقم الكامل مشفراً ولا يُكشف إلا عند الطلب لدور "
        "يملك صلاحية كاملة على البيانات البنكية، ويُسجَّل كل كشف في سجل التدقيق.",
    ),
    "platform_accounts.iban": (
        "The account's IBAN with only its last four characters shown; the full IBAN is kept encrypted and revealed "
        "only on request to a role with full bank access, each time recorded in the audit trail.",
        "رقم IBAN للحساب ولا يظهر منه إلا آخر أربعة أحرف؛ ويُحفظ كاملاً مشفراً ولا يُكشف إلا عند الطلب لدور يملك "
        "صلاحية كاملة على البيانات البنكية، ويُسجَّل كل كشف في سجل التدقيق.",
    ),
    "platform_accounts.swift": (
        "The bank's SWIFT code, used for transfers to the account.",
        "رمز SWIFT للبنك، ويُستخدم في التحويلات إلى الحساب.",
    ),
    "platform_accounts.country": (
        "The country where the account is held; ledger entries for money that went through it take this country "
        "when their property gives none.",
        "الدولة التي يوجد فيها الحساب؛ وتأخذ قيود الدفتر الخاصة بالأموال التي مرت به هذه الدولة إذا لم يحدد "
        "عقارها دولة.",
    ),
    "platform_accounts.currency": (
        "The account's currency (three-letter code); a statement line with no currency of its own takes this one.",
        "عملة الحساب (رمز من ثلاثة أحرف)؛ وحركة الكشف التي لا تحمل عملة خاصة بها تأخذ هذه العملة.",
    ),
    "platform_accounts.purpose": (
        "What the account is used for: client money, operating / revenue, payouts, or payment gateway settlement.",
        "الغرض من الحساب: أموال العملاء، أو التشغيل والإيرادات، أو المدفوعات للأطراف، أو تسويات بوابات الدفع.",
    ),
    "platform_accounts.active": (
        "Yes while the account is in use; only an active account can be chosen when settling a deposit or "
        "withdrawal, or serve as a default.",
        "نعم ما دام الحساب مستخدماً؛ ولا يمكن اختيار إلا الحساب النشط عند تسوية إيداع أو سحب، أو اعتماده حساباً "
        "افتراضياً.",
    ),
    "platform_accounts.default_deposit": (
        "Yes for the one account bank-transfer top-ups are booked to when staff name no other; used only while the "
        "account is active.",
        "نعم للحساب الوحيد الذي تُسجَّل عليه الإيداعات بالتحويل البنكي ما لم يحدد الموظفون حساباً آخر؛ ولا "
        "يُستخدم إلا ما دام الحساب نشطاً.",
    ),
    "platform_accounts.default_payout": (
        "Yes for the one account bank withdrawals — clients' and liquidity providers' — are paid from when staff "
        "name no other; used only while the account is active.",
        "نعم للحساب الوحيد الذي تُصرف منه السحوبات البنكية للعملاء ولمزودي السيولة ما لم يحدد الموظفون حساباً "
        "آخر؛ ولا يُستخدم إلا ما دام الحساب نشطاً.",
    ),
    # ------------------------------------------------------------------ bank statement lines
    "statement_lines.booked": (
        "The date the bank booked the line, as on the statement.",
        "التاريخ الذي قيّد فيه البنك الحركة كما يظهر في الكشف.",
    ),
    "statement_lines.account": (
        "The platform bank account whose statement the line comes from.",
        "الحساب البنكي للمنصة الذي وردت الحركة في كشفه.",
    ),
    "statement_lines.amount": (
        "The line's amount as on the statement, in the line's own currency (shown in the Currency column): "
        "positive for money in, negative for money out; totals are shown only within one currency.",
        "مبلغ الحركة كما في الكشف بعملة الحركة نفسها (الظاهرة في عمود العملة): موجب للوارد وسالب للصادر؛ ولا "
        "يظهر الإجمالي إلا داخل عملة واحدة.",
    ),
    "statement_lines.money_in": (
        "The line's amount when it is money coming in, in the line's own currency (shown in the Currency column); "
        "zero on outgoing lines.",
        "مبلغ الحركة إذا كانت وارداً بعملة الحركة نفسها (الظاهرة في عمود العملة)؛ ويكون صفراً في الحركات الصادرة.",
        "The amount when it is above zero, else zero.",
        "المبلغ إذا كان أكبر من صفر، وإلا فصفر.",
    ),
    "statement_lines.money_out": (
        "The line's amount when it is money going out, shown as a positive figure in the line's own currency "
        "(shown in the Currency column); zero on incoming lines.",
        "مبلغ الحركة إذا كانت صادراً، ويظهر رقماً موجباً بعملة الحركة نفسها (الظاهرة في عمود العملة)؛ ويكون صفراً "
        "في الحركات الواردة.",
        "The amount with its sign reversed when it is below zero, else zero.",
        "المبلغ بعكس إشارته إذا كان أقل من صفر، وإلا فصفر.",
    ),
    "statement_lines.currency": (
        "The line's currency as given in the statement file, or the account's currency when the file gives none.",
        "عملة الحركة كما وردت في ملف الكشف، أو عملة الحساب إذا لم يذكرها الملف.",
    ),
    "statement_lines.reference": (
        "The bank's reference for the transaction, as on the statement; used to match the line to a top-up or "
        "withdrawal.",
        "مرجع البنك للعملية كما في الكشف، ويُستخدم لمطابقة الحركة مع إيداع أو سحب.",
    ),
    "statement_lines.counterparty": (
        "The name of the payer or beneficiary, as on the statement; blank when the statement gives none.",
        "اسم الدافع أو المستفيد كما في الكشف؛ ويكون فارغاً إذا لم يذكره الكشف.",
    ),
    "statement_lines.description": (
        "The bank's narrative for the line, as on the statement; a top-up's reference found in it helps match the "
        "line.",
        "البيان الذي كتبه البنك للحركة كما في الكشف، ووجود مرجع الإيداع فيه يساعد على مطابقة الحركة.",
    ),
    "statement_lines.matched": (
        "The platform record the line was matched to — a bank top-up, a client's or liquidity provider's "
        "withdrawal (by its reference), or a gateway payout (by the gateway's payout reference); blank while unmatched.",
        "سجل المنصة الذي طوبقت معه الحركة — إيداع بنكي، أو سحب لعميل أو لمزود سيولة (بمرجعه)، أو تحويل من بوابة "
        "دفع (بمرجع التحويل لدى البوابة)؛ ويكون فارغاً ما دامت الحركة غير مطابقة.",
        "Matched automatically to a completed top-up or withdrawal of that account dated within 5 days with the "
        "same amount (a withdrawal's before or after its fee) — by its reference in the line, else as the only "
        "candidate — or matched by staff by hand.",
        "تتم المطابقة تلقائياً مع إيداع أو سحب مكتمل لذلك الحساب خلال 5 أيام وبالمبلغ نفسه (للسحب قبل رسومه أو "
        "بعدها) — بوجود مرجعه في الحركة، وإلا إذا كان المرشح الوحيد — أو يطابقها الموظفون يدوياً.",
    ),
    "statement_lines.batch": (
        "The code of the import the line came in with; every line imported from the same file shares it.",
        "رمز عملية الاستيراد التي وصلت بها الحركة، وتشترك فيه كل الحركات المستوردة من الملف نفسه.",
    ),
    # ------------------------------------------------------------------ document archive
    "documents.party": (
        "The e-mail of the account the document belongs to; it opens the party's own profile (investor, developer, "
        "owner, broker…).",
        "البريد الإلكتروني للحساب الذي يعود إليه المستند، ويُفتح منه ملف الطرف نفسه (مستثمر، أو مطور، أو مالك، "
        "أو وسيط…).",
    ),
    "documents.party_type": (
        "The capacity in which the party submitted the document — investor, developer, owner, broker, liquidity "
        "provider or partner; for a role application, the role applied for.",
        "الصفة التي قدّم بها الطرف المستند — مستثمر، أو مطور، أو مالك، أو وسيط، أو مزود سيولة، أو شريك؛ وفي "
        "طلب الدور: الدور المطلوب.",
    ),
    "documents.type": (
        "What the document is (passport, ID card, selfie, proof of address, company documents, licence…), from the "
        "platform's own upload types or Sumsub's; an unknown type is shown in plain words.",
        "نوع المستند (جواز سفر، أو بطاقة هوية، أو صورة شخصية، أو إثبات عنوان، أو مستندات شركة، أو رخصة…)، وفق "
        "أنواع الرفع في المنصة أو أنواع Sumsub؛ ويظهر النوع غير المعروف بكلمات مقروءة.",
    ),
    "documents.country": (
        "The country that issued the document, as reported by Sumsub; blank for documents uploaded on the platform "
        "itself.",
        "الدولة المُصدِرة للمستند كما يذكرها Sumsub؛ ويكون فارغاً للمستندات المرفوعة على المنصة نفسها.",
    ),
    "documents.submitted": (
        "When the party submitted the document: the date Sumsub received it, or the upload time on the platform "
        "(for a broker's licence, when it was submitted).",
        "وقت تقديم الطرف للمستند: تاريخ استلام Sumsub له، أو وقت رفعه على المنصة (ولرخصة الوسيط وقت تقديمها).",
    ),
    "documents.expires": (
        "The document's expiry date when known (Sumsub's valid-until date or the expiry recorded with the upload); "
        "blank when none is recorded.",
        "تاريخ انتهاء صلاحية المستند إن كان معروفاً (تاريخ الصلاحية لدى Sumsub أو تاريخ الانتهاء المسجل مع "
        "الرفع)؛ ويكون فارغاً إذا لم يُسجَّل.",
    ),
    "documents.review": (
        "The review result: pending, approved or rejected (Sumsub's answer or the platform's own review), or "
        "expired once the expiry date has passed.",
        "نتيجة المراجعة: قيد الانتظار (لم تُراجع بعد)، أو معتمد، أو مرفوض (حسب إجابة Sumsub أو مراجعة المنصة "
        "نفسها)، أو منتهي بعد مرور تاريخ انتهاء الصلاحية.",
    ),
    "documents.version": (
        "The file's version: 1 for the first file of an upload, one more each time the party replaced it; an older "
        "file kept on record keeps the number it had.",
        "رقم إصدار الملف: 1 لأول ملف في الرفع، ويزيد واحداً في كل مرة يستبدله الطرف؛ والملف الأقدم المحفوظ "
        "يحتفظ برقمه السابق.",
    ),
    "documents.approved_version": (
        "Yes when this file is the version approved at review; No for a version not approved, an older file "
        "replaced by a newer one, or a document that has expired.",
        "نعم عندما يكون هذا الملف هو الإصدار المعتمد في المراجعة؛ ولا للإصدار غير المعتمد، أو الملف الأقدم الذي "
        "استُبدل بأحدث، أو المستند المنتهي الصلاحية.",
    ),
    "documents.archive": (
        "Whether Capimax holds a copy: kept at Capimax, available only at Sumsub (the provider refused the "
        "download), or retrieval failed (tried again by the next archiving run).",
        "هل توجد نسخة لدى كابيماكس: محفوظ لدى كابيماكس، أو متاح فقط لدى Sumsub (رفض المزود التنزيل)، أو تعذّر "
        "الاسترجاع (وتُعاد المحاولة في تشغيل الأرشفة التالي).",
    ),
    "documents.archived": (
        "When the copy was stored in Capimax's archive; blank while no copy is held.",
        "وقت حفظ النسخة في أرشيف كابيماكس؛ ويكون فارغاً ما دامت لا توجد نسخة محفوظة.",
    ),
    "documents.reference": (
        "Sumsub's applicant and image identifiers for a document verified through Sumsub; blank for documents "
        "uploaded on the platform itself.",
        "معرّفا المتقدم والصورة لدى Sumsub للمستند الذي جرى التحقق منه عبر Sumsub؛ ويكون فارغاً للمستندات "
        "المرفوعة على المنصة نفسها.",
    ),
    "documents.sha256": (
        "The SHA-256 fingerprint of the archived file, which proves the stored copy has not changed since it was "
        "archived; blank while no copy is held.",
        "بصمة SHA-256 للملف المؤرشف، وهي تثبت أن النسخة المحفوظة لم تتغير منذ أرشفتها؛ وتكون فارغة ما دامت لا "
        "توجد نسخة محفوظة.",
    ),
    # ------------------------------------------------------------------ downloads & background jobs
    "jobs.date": (
        "When the job was requested and queued.",
        "وقت طلب المهمة ووضعها في قائمة الانتظار.",
    ),
    "jobs.kind": (
        "What the job does: build an export file or a scheduled report, take a snapshot, run a reconciliation or "
        "the daily data-quality checks, archive documents, or build a funding pack or an approved report.",
        "ما تقوم به المهمة: إعداد ملف تصدير أو تقرير مجدول، أو التقاط لقطة، أو تشغيل مطابقة أو فحوص جودة البيانات "
        "اليومية، أو أرشفة المستندات، أو إعداد حزمة تمويل أو تقرير معتمد.",
    ),
    "jobs.title": (
        "What the job is for: the file's or report's title, the funding pack's title, or a fixed English name such "
        "as Daily snapshot or Nightly reconciliation.",
        "الغرض من المهمة: عنوان الملف أو التقرير، أو عنوان حزمة التمويل، أو اسم ثابت بالإنجليزية مثل اللقطة "
        "اليومية أو المطابقة الليلية.",
    ),
    "jobs.by": (
        'The e-mail of the staff member the job was run for — whoever asked for it, or for a scheduled report the '
        'recipient whose access it used; "schedule" for the automatic daily snapshot and data-quality check and the '
        'nightly reconciliation and archiving.',
        "البريد الإلكتروني للموظف الذي نُفّذت المهمة لأجله — من طلبها، أو في التقرير المجدول المستلم الذي أُعد "
        "الملف بصلاحياته؛ والقيمة schedule للمهام التلقائية: اللقطة وفحص جودة البيانات اليوميان، والمطابقة "
        "والأرشفة الليليتان.",
        'The e-mail of the staff account recorded on the job, or "schedule" when none is recorded (also if that '
        'account was later deleted).',
        "البريد الإلكتروني لحساب الموظف المسجَّل على المهمة، أو القيمة schedule إذا لم يُسجَّل حساب (وكذلك إذا "
        "حُذف ذلك الحساب لاحقاً).",
    ),
    "jobs.status": (
        "Queued (waiting to start), running, ready (finished) or failed (see the error); a job whose worker stops "
        "responding is started again, and fails after three attempts.",
        "في الانتظار (لم تبدأ بعد)، أو قيد التشغيل، أو جاهز (اكتملت)، أو فشل (انظر الخطأ)؛ والمهمة التي يتوقف "
        "منفّذها عن الاستجابة يُعاد تشغيلها، وتُعدّ فاشلة بعد ثلاث محاولات.",
    ),
    "jobs.progress": (
        "How far the job has got, from 0 to 100 per cent; 100 once it is ready, while a failed job keeps the "
        "figure it had reached.",
        "مدى تقدم المهمة من 0 إلى 100 بالمئة؛ وتصبح 100 عند اكتمالها، أما المهمة الفاشلة فتحتفظ بالنسبة التي "
        "بلغتها.",
    ),
    "jobs.rows": (
        "How many rows the result holds: rows of an export or report file, records in a snapshot, exceptions a "
        "reconciliation found, checks run, documents in the archive, KPIs in a funding pack; blank until it finishes.",
        "عدد الصفوف في النتيجة: صفوف ملف التصدير أو التقرير، أو سجلات اللقطة، أو الاستثناءات التي وجدتها المطابقة، "
        "أو الفحوص التي أُجريت، أو المستندات في الأرشيف، أو المؤشرات في حزمة التمويل؛ ويكون فارغاً حتى تنتهي المهمة.",
    ),
    "jobs.file": (
        "The name of the file the job produced, for exports and scheduled reports; blank until it is ready, and for "
        "jobs that make no download here (snapshots, checks, archiving, funding packs, whose files stay with the pack).",
        "اسم الملف الذي أنتجته المهمة في التصدير والتقارير المجدولة؛ ويكون فارغاً حتى يجهز الملف، وللمهام التي لا "
        "تنتج ملفاً للتنزيل هنا (اللقطات والفحوص والأرشفة وحزم التمويل التي تبقى ملفاتها مع الحزمة).",
    ),
    "jobs.finished": (
        "When the job finished, ready or failed; blank while it is queued or running.",
        "وقت انتهاء المهمة، جاهزة أو فاشلة؛ ويكون فارغاً ما دامت في الانتظار أو قيد التشغيل.",
    ),
    "jobs.error": (
        "Why the job failed, with technical details for the support team; blank unless it failed.",
        "سبب فشل المهمة مع تفاصيل تقنية لفريق الدعم؛ ويكون فارغاً ما لم تفشل.",
    ),
}
