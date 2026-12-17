"""Arabic for the Control Center API's own messages (validation errors, refusals, not-found).

Messages are written once, in English, where they are raised; an Arabic reader gets them through
`translate()` (applied to every error response by ControlView). EXACT maps a whole message;
PATTERNS cover messages built with figures or names (f-strings). Unknown text is returned as is."""
from __future__ import annotations

import re

# Arabic labels reused below (statuses and capabilities appear inside several messages).
_CAPS = {
    "numbers": "الأرقام والتقارير",
    "personal": "البيانات الشخصية",
    "id_documents": "وثائق الهوية",
    "bank": "البيانات البنكية",
    "edit": "التعديل",
    "approve": "الاعتماد",
    "export": "التصدير",
}
_MONEY_STATUS = {"pending": "قيد الانتظار", "processing": "قيد المعالجة", "completed": "مكتمل", "failed": "فاشل"}
_REQUEST_STATUS = {
    "pending approval": "بانتظار الاعتماد",
    "approved & executed": "معتمد ومنفَّذ",
    "rejected": "مرفوض",
    "approved — execution failed": "معتمد — تعذّر التنفيذ",
    "cancelled by maker": "ملغى من مقدِّمه",
}
_SUBJECTS = {"investor": "المستثمر", "property": "العقار", "liquidity provider": "مزود السيولة", "broker": "الوسيط"}

EXACT: dict[str, str] = {
    # ---- Access / roles --------------------------------------------------------------------- #
    "You do not have access to the Control Center.": "لا تملك صلاحية الوصول إلى مركز التحكم.",
    "No Control Center access.": "لا تملك صلاحية الوصول إلى مركز التحكم.",
    "A value in this link is not valid.": "إحدى القيم في هذا الرابط غير صالحة.",
    "A property in a project is linked to that project's developer account. Choose the project's developer, "
    "or move the property to one of this developer's projects.":
        "العقار الذي ينتمي إلى مشروع يُربط بحساب مطور ذلك المشروع. اختر مطور المشروع، أو انقل العقار إلى أحد مشاريع هذا المطور.",
    **{f"Your role does not allow this ({c}).": f"صلاحيات دورك لا تسمح بذلك ({ar})." for c, ar in _CAPS.items()},
    "Your role cannot download data.": "صلاحيات دورك لا تسمح بتنزيل البيانات.",
    "Your role cannot open this list.": "صلاحيات دورك لا تسمح بفتح هذه القائمة.",
    "Your role cannot download this list.": "صلاحيات دورك لا تسمح بتنزيل هذه القائمة.",
    "A definition you changed is approved by a different staff member.":
        "التعريف الذي عدّلته يعتمده موظف آخر.",
    "Every entry left to approve in this list was changed by you — a different staff member approves it.":
        "كل البنود المتبقية للاعتماد في هذه القائمة عدّلتها أنت — يعتمدها موظف آخر.",
    "A pack is approved by a different staff member than the one who prepared it.":
        "تعتمد الحزمة من موظف غير الذي أعدّها.",
    "Your role cannot open this report.": "صلاحيات دورك لا تسمح بفتح هذا التقرير.",
    "Select at most 5,000 rows — or download all the filtered results.":
        "اختر 5,000 صف كحد أقصى — أو نزّل كل النتائج المطابقة للفلاتر.",
    "Your role cannot run a report narrowed to one person.": "صلاحيات دورك لا تسمح بتشغيل تقرير مقصور على شخص واحد.",
    "Stopped: the worker stopped responding three times.": "توقف: توقّف المعالج عن الاستجابة ثلاث مرات.",
    "The file could not be prepared.": "تعذّر تجهيز الملف.",
    "This report is narrowed to one person — only roles that see personal data can receive it.":
        "هذا التقرير مقصور على شخص واحد — لا يستلمه إلا من يرى دوره البيانات الشخصية.",
    "Your role cannot start a reconciliation.": "صلاحيات دورك لا تسمح ببدء المطابقة.",
    "Your role cannot prepare distributions.": "صلاحيات دورك لا تسمح بإعداد التوزيعات.",
    "Your role cannot record corrections.": "صلاحيات دورك لا تسمح بتسجيل التصحيحات.",
    "Your role cannot work on exceptions.": "صلاحيات دورك لا تسمح بمعالجة الاستثناءات.",
    "Your role cannot open identity documents.": "صلاحيات دورك لا تسمح بفتح وثائق الهوية.",
    "Your role can view documents but not download them.": "صلاحيات دورك تسمح بعرض الوثائق دون تنزيلها.",
    "Your role cannot change the archive policy.": "صلاحيات دورك لا تسمح بتعديل سياسة الأرشفة.",
    "Your role cannot run the archive.": "صلاحيات دورك لا تسمح بتشغيل الأرشفة.",
    "Your role cannot approve requests.": "صلاحيات دورك لا تسمح باعتماد الطلبات.",
    "Your role cannot reject requests.": "صلاحيات دورك لا تسمح برفض الطلبات.",
    "Your role cannot file this request.": "صلاحيات دورك لا تسمح بتقديم هذا الطلب.",
    "Your role cannot see financial figures, so it cannot file money requests.":
        "صلاحيات دورك لا تسمح بالاطلاع على الأرقام المالية، لذا لا يمكنه تقديم طلبات مالية.",
    "Your role cannot see financial figures, so it cannot approve money requests.":
        "صلاحيات دورك لا تسمح بالاطلاع على الأرقام المالية، لذا لا يمكنه اعتماد طلبات مالية.",
    "Your role cannot see this breakdown (it groups by data your role sees masked).":
        "صلاحيات دورك لا تسمح بعرض هذا التفصيل (فهو مجمَّع حسب بيانات تظهر لدورك مخفية).",
    "Only the general manager can manage roles.": "إدارة الأدوار متاحة للمدير العام فقط.",
    "Only the general manager can manage staff access.": "إدارة صلاحيات الموظفين متاحة للمدير العام فقط.",
    "Both the English and Arabic names are required.": "الاسمان الإنجليزي والعربي مطلوبان.",
    "A role with this code already exists.": "يوجد دور بهذا الرمز بالفعل.",
    "The general manager always has full access.": "يتمتع المدير العام دائماً بصلاحيات كاملة.",
    "The name cannot be empty.": "لا يمكن ترك الاسم فارغاً.",
    "Built-in roles can be edited but not deleted.": "يمكن تعديل الأدوار الأساسية لكن لا يمكن حذفها.",
    "Move the staff members on this role to another role first.": "انقل الموظفين المسندين إلى هذا الدور إلى دور آخر أولاً.",
    "You cannot remove your own access.": "لا يمكنك إلغاء صلاحيات الوصول الخاصة بك.",
    "You cannot lower your own access.": "لا يمكنك تخفيض صلاحياتك الخاصة.",
    "Unknown role.": "الدور غير معروف.",
    "permissions must be an object.": "يجب أن تكون الصلاحيات (permissions) كائناً.",
    "Registering a bank account needs full access to bank data.":
        "تسجيل حساب بنكي يتطلب صلاحية كاملة على البيانات البنكية.",
    "Changing a bank account needs full access to bank data.":
        "تعديل حساب بنكي يتطلب صلاحية كاملة على البيانات البنكية.",
    "Importing statements needs access to bank data.": "استيراد كشوف البنك يتطلب صلاحية الوصول إلى البيانات البنكية.",
    "Preparing a pack needs full access to the figures.": "إعداد الحزمة يتطلب صلاحية كاملة على الأرقام.",
    "Approving needs full access to the figures.": "الاعتماد يتطلب صلاحية كاملة على الأرقام.",
    "Only staff who can approve may approve a pack.": "لا يعتمد الحزمة إلا الموظفون المخوَّلون بالاعتماد.",
    "Only staff who can approve may approve a report.": "لا يعتمد التقرير إلا الموظفون المخوَّلون بالاعتماد.",
    "The internal version contains data your role does not see — use the external version.":
        "تحتوي النسخة الداخلية على بيانات لا تظهر لدورك — استخدم النسخة الخارجية.",
    "This approved copy contains data your role does not see.": "تحتوي هذه النسخة المعتمدة على بيانات لا تظهر لدورك.",
    "Only the person who saved this template (or the general manager) can change it.":
        "لا يعدّل هذا القالب إلا من حفظه (أو المدير العام).",

    # ---- Not found / files ------------------------------------------------------------------ #
    "Unknown dataset.": "مصدر البيانات غير معروف.",
    "Unknown file format.": "صيغة الملف غير معروفة.",
    "The file is no longer available.": "الملف لم يعد متاحاً.",
    "Record not found.": "السجل غير موجود.",
    "Unknown record.": "السجل غير معروف.",
    "Unknown property.": "العقار غير معروف.",
    "Unknown project.": "المشروع غير معروف.",
    "Unknown status.": "الحالة غير معروفة.",
    "Unknown developer account.": "حساب المطوّر غير معروف.",
    "Unknown owner account.": "حساب المالك غير معروف.",
    "Unknown distribution.": "التوزيع غير معروف.",
    "Unknown KPI.": "مؤشر الأداء غير معروف.",
    "Unknown screen.": "الشاشة غير معروفة.",
    "Unknown report.": "التقرير غير معروف.",
    "Unknown template.": "القالب غير معروف.",
    "Unknown library report.": "تقرير المكتبة غير معروف.",
    "Unknown subject.": "الجهة المطلوبة غير معروفة.",
    "Unknown schedule.": "الجدولة غير معروفة.",
    "Unknown staff member.": "الموظف غير معروف.",
    "Unknown action.": "الإجراء غير معروف.",
    "Unknown purpose.": "الغرض غير معروف.",
    "Unknown figure.": "الرقم غير معروف.",
    "Choose a report, a saved template or a dashboard screen.": "اختر تقريراً أو قالباً محفوظاً أو شاشة من لوحة المؤشرات.",
    "Unknown dashboard screen.": "شاشة لوحة المؤشرات غير معروفة.",
    "Choose the team that owns this entry.": "اختر الفريق المسؤول عن هذا البند.",
    "Choose the team that owns this entry before approving it.": "اختر الفريق المسؤول عن هذا البند قبل اعتماده.",
    "Nothing to approve in this list — every entry shown is approved already or has no owning team.":
        "لا شيء للاعتماد في هذه القائمة — كل بند معروض معتمد بالفعل أو بلا فريق مسؤول.",
    "Enter the corrected figure as a number.": "أدخل الرقم المصحَّح كقيمة رقمية.",
    "This figure is the position at approval — the period does not apply, so a later position is not a correction of this report.":
        "هذا الرقم هو الموقف وقت الاعتماد — لا تنطبق عليه الفترة، فالموقف في يوم لاحق ليس تصحيحاً لهذا التقرير.",
    "This document is not kept at Capimax (see its archive status).":
        "هذه الوثيقة غير محفوظة لدى Capimax (راجع حالة أرشفتها).",
    "The archived file is missing.": "الملف المؤرشف مفقود.",
    "Not found.": "غير موجود.",
    "Authentication credentials were not provided.": "لم يتم تقديم بيانات تسجيل الدخول.",
    "You do not have permission to perform this action.": "لا تملك صلاحية تنفيذ هذا الإجراء.",
    "Given token not valid for any token type": "رمز الدخول غير صالح، يرجى تسجيل الدخول من جديد.",

    # ---- Generic input ---------------------------------------------------------------------- #
    "Enter a number.": "أدخل رقماً.",
    "Choose the file language (English or Arabic).": "اختر لغة الملف (العربية أو الإنجليزية).",
    "Must be a whole number.": "يجب أن يكون عدداً صحيحاً.",
    "Out of range.": "القيمة خارج النطاق المسموح.",
    "Choose a date (YYYY-MM-DD).": "اختر تاريخاً (YYYY-MM-DD).",
    "Use the date format YYYY-MM-DD.": "استخدم صيغة التاريخ YYYY-MM-DD.",
    "Invalid period (use YYYY-MM-DD).": "الفترة غير صالحة (استخدم YYYY-MM-DD).",
    "The period starts after it ends.": "تاريخ بداية الفترة يقع بعد تاريخ نهايتها.",
    "Amounts cannot be negative.": "لا يمكن أن تكون المبالغ سالبة.",
    "The value cannot be negative.": "لا يمكن أن تكون القيمة سالبة.",
    "Enter a percentage from 0 to 100.": "أدخل نسبة مئوية من 0 إلى 100.",
    "The share is between 0 and 100 %.": "يجب أن تكون الحصة بين 0 و100 %.",

    # ---- Projects, owners, rent periods ----------------------------------------------------- #
    "Name the project.": "أدخل اسم المشروع.",
    "Move its properties to another project first.": "انقل عقارات هذا المشروع إلى مشروع آخر أولاً.",
    "That distribution belongs to another property.": "هذا التوزيع يخص عقاراً آخر.",
    "This property already has a rent period with these dates.": "لهذا العقار فترة إيجار بهذه التواريخ بالفعل.",
    "This period is linked to a distribution — unlink it first.": "هذه الفترة مرتبطة بتوزيع — ألغِ الربط أولاً.",

    # ---- Bank accounts, statements, FX ------------------------------------------------------ #
    "Name the account (e.g. Client money — Emirates NBD USD).":
        "أدخل اسماً للحساب (مثل: أموال العملاء — Emirates NBD USD).",
    "Currency is a 3-letter code (USD, AED, EGP…).": "العملة رمز من 3 أحرف (USD، AED، EGP…).",
    "Choose the platform bank account this statement belongs to.": "اختر الحساب البنكي للمنصة الذي يخصه هذا الكشف.",
    "Attach the statement file (CSV).": "أرفق ملف كشف البنك (CSV).",
    "The file is larger than 5 MB.": "حجم الملف أكبر من 5 ميغابايت.",
    "Upload the statement as CSV (export it from the bank's online banking).":
        "ارفع كشف البنك بصيغة CSV (صدّره من الخدمات المصرفية الإلكترونية للبنك).",
    "The file needs a date column and an amount column (or credit / debit columns).":
        "يجب أن يحتوي الملف على عمود للتاريخ وعمود للمبلغ (أو عمودَي دائن / مدين).",
    "The file has no statement lines.": "لا يحتوي الملف على أي أسطر في الكشف.",
    "Match a line to a deposit or a withdrawal.": "طابِق السطر مع عملية إيداع أو سحب.",
    "That record does not exist.": "هذا السجل غير موجود.",
    "That record is already matched to another bank line.": "هذا السجل مطابَق بالفعل مع سطر آخر في كشف البنك.",
    "Incoming lines match deposits; outgoing lines match withdrawals.":
        "الأسطر الواردة تُطابَق مع الإيداعات، والأسطر الصادرة تُطابَق مع عمليات السحب.",
    "Enter the currency code (not USD — the reporting currency).": "أدخل رمز العملة (غير USD — عملة التقارير).",
    "Choose the rate date (YYYY-MM-DD).": "اختر تاريخ سعر الصرف (YYYY-MM-DD).",
    "Enter the USD value of one unit.": "أدخل قيمة الوحدة الواحدة بالدولار الأمريكي.",
    "The rate must be above zero.": "يجب أن يكون سعر الصرف أكبر من صفر.",

    # ---- Reconciliation & exceptions -------------------------------------------------------- #
    "A reconciliation is already running — its results will appear shortly.":
        "هناك مطابقة قيد التشغيل بالفعل — ستظهر نتائجها قريباً.",
    "Please describe what was done (at least a few words).": "يرجى وصف ما تم القيام به (بضع كلمات على الأقل).",
    "Write the action taken.": "اكتب الإجراء المتخذ.",

    # ---- Funding packs, reports, templates, schedules --------------------------------------- #
    "Give the pack a title (e.g. Q3 2026 funding pack).": "أدخل عنواناً للحزمة (مثل: حزمة تمويل الربع الثالث 2026).",
    "Choose the pack period (YYYY-MM-DD).": "اختر فترة الحزمة (YYYY-MM-DD).",
    "An approved pack is frozen.": "الحزمة المعتمدة مجمَّدة ولا يمكن تعديلها.",
    "An approved pack is frozen — prepare a new one.": "الحزمة المعتمدة مجمَّدة — أعِدّ حزمة جديدة.",
    "Already approved.": "معتمدة بالفعل.",
    "The pack files are still being prepared.": "ملفات الحزمة لا تزال قيد الإعداد.",
    "The pack is being rebuilt — approve it when it is ready.": "يُعاد إنشاء الحزمة الآن — اعتمدها عندما تصبح جاهزة.",
    "The funding pack is prepared in Funding & acquisition packs.":
        "تُعَدّ حزمة التمويل من قسم «حزم التمويل والاستحواذ».",
    "Funding packs are approved in Funding & acquisition packs.":
        "تُعتمَد حزم التمويل من قسم «حزم التمويل والاستحواذ».",
    "Write the definition (at least a few words).": "اكتب التعريف (بضع كلمات على الأقل).",
    "Choose a reference date (YYYY-MM-DD).": "اختر التاريخ المرجعي (YYYY-MM-DD).",
    "The reference date cannot be in the future.": "لا يمكن أن يكون التاريخ المرجعي في المستقبل.",
    "Choose a report or a saved template.": "اختر تقريراً أو قالباً محفوظاً.",
    "Choose a report.": "اختر تقريراً.",
    **{f"Choose the {s} for this statement.": f"اختر {ar} لهذا الكشف." for s, ar in _SUBJECTS.items()},
    "Explain the correction (at least 10 characters).": "اشرح التصحيح (10 أحرف على الأقل).",
    "Enter the corrected value.": "أدخل القيمة المصحَّحة.",
    "The template settings are not valid.": "إعدادات القالب غير صالحة.",
    "Choose a data source.": "اختر مصدر البيانات.",
    "Unknown column in the template.": "عمود غير معروف في القالب.",
    "Unknown filter in the template.": "عامل تصفية غير معروف في القالب.",
    "Unknown sort column.": "عمود الترتيب غير معروف.",
    "Group by at most two columns.": "يمكن التجميع حسب عمودين كحد أقصى.",
    "Unknown period grouping.": "تجميع الفترة غير معروف.",
    "Unknown grouping column.": "عمود التجميع غير معروف.",
    "At most six measures.": "ستة مقاييس كحد أقصى.",
    "Unknown measure.": "المقياس غير معروف.",
    "A measure needs a column that can be added up.": "يحتاج المقياس إلى عمود يمكن جمعه.",
    "Sum and average need a number column.": "يحتاج المجموع والمتوسط إلى عمود رقمي.",
    "Give the template a name.": "أدخل اسماً للقالب.",
    "Choose how often the report is sent.": "اختر عدد مرات إرسال التقرير.",
    "Recipients must be a list of e-mails.": "يجب أن يكون المستلمون قائمة من عناوين البريد الإلكتروني.",
    "Choose staff members.": "اختر الموظفين.",
    "The person who set up this schedule no longer has access — create a new one.":
        "لم يعد لمنشئ هذه الجدولة صلاحية الوصول — أنشئ جدولة جديدة.",
    "Nobody on this schedule can receive files.": "لا أحد في هذه الجدولة يمكنه استلام الملفات.",

    # ---- Approvals (maker–checker) ---------------------------------------------------------- #
    "Account not found.": "الحساب غير موجود.",
    "amount must be a number.": "يجب أن يكون المبلغ رقماً.",
    "amount must be positive.": "يجب أن يكون المبلغ أكبر من صفر.",
    "pool_amount_usd must be a number.": "يجب أن يكون مبلغ التوزيع (pool_amount_usd) رقماً.",
    "pool_amount_usd must be positive.": "يجب أن يكون مبلغ التوزيع (pool_amount_usd) أكبر من صفر.",
    "direction must be credit or debit.": "يجب أن يكون الاتجاه credit (إضافة) أو debit (خصم).",
    "A memo shown on the investor's statement is required.": "يجب إدخال بيان يظهر في كشف حساب المستثمر.",
    "The wallet no longer holds enough for this debit.": "لم يعد رصيد المحفظة كافياً لهذا الخصم.",
    "Unknown settlement action.": "إجراء التسوية غير معروف.",
    "Deposit not found.": "الإيداع غير موجود.",
    "Withdrawal not found.": "عملية السحب غير موجودة.",
    "Only bank-transfer deposits are settled by hand.": "تُسوّى يدوياً إيداعات التحويل البنكي فقط.",
    "Only a pending Stripe withdrawal can be sent through Stripe.":
        "لا يمكن إرسال عملية سحب عبر Stripe إلا إذا كانت قيد الانتظار ومسجّلة عبر Stripe.",
    "This withdrawal is being paid automatically through Stripe right now — it can't be settled by hand. "
    "Check the Stripe dashboard; it completes or fails on its own.":
        "يجري دفع عملية السحب هذه تلقائياً عبر Stripe الآن — لا يمكن تسويتها يدوياً. "
        "راجع لوحة تحكم Stripe؛ فهي تكتمل أو تفشل تلقائياً.",
    "This deposit was already credited.": "تمت إضافة هذا الإيداع إلى المحفظة بالفعل.",
    "This deposit was credited in the meantime.": "أُضيف هذا الإيداع إلى المحفظة في هذه الأثناء.",
    **{f"This deposit is already {s}.": f"هذا الإيداع في حالة «{ar}» بالفعل." for s, ar in _MONEY_STATUS.items()},
    **{f"This withdrawal is already {s}.": f"عملية السحب هذه في حالة «{ar}» بالفعل." for s, ar in _MONEY_STATUS.items()},
    **{f"This request is already {s}.": f"هذا الطلب في حالة «{ar}» بالفعل." for s, ar in _REQUEST_STATUS.items()},
    "This property has no paid-up holders to distribute to.": "لا يوجد لهذا العقار مالكون مسددون للتوزيع عليهم.",
    "The property no longer has paid-up holders.": "لم يعد لهذا العقار مالكون مسددون.",
    "Property not found.": "العقار غير موجود.",
    "pay_date must be a date (YYYY-MM-DD).": "يجب أن يكون تاريخ الدفع (pay_date) تاريخاً بصيغة YYYY-MM-DD.",
    "The rent period does not belong to this property.": "فترة الإيجار لا تخص هذا العقار.",
    "This rent period has already been distributed.": "تم توزيع فترة الإيجار هذه بالفعل.",
    "The holders of this property changed since the request was filed, so the split the approver reviewed "
    "is no longer accurate. Nothing was paid — please file the request again.":
        "تغيّر مالكو هذا العقار منذ تقديم الطلب، لذا لم يعد التقسيم الذي راجعه المعتمِد دقيقاً. "
        "لم يُدفع أي مبلغ — يرجى تقديم الطلب من جديد.",
    "action must be approve or mark_paid.": "يجب أن يكون الإجراء approve (اعتماد) أو mark_paid (تسجيل الدفع).",
    "Select at least one commission.": "اختر عمولة واحدة على الأقل.",
    "Select commissions of one broker at a time.": "اختر عمولات وسيط واحد في كل مرة.",
    "Enter the reference of the broker's completed wallet withdrawal that paid these commissions.":
        "أدخل مرجع عملية السحب المكتملة من محفظة الوسيط التي دُفعت بها هذه العمولات.",
    "Some commissions changed state since the request.": "تغيّرت حالة بعض العمولات منذ تقديم الطلب.",
    "Some commissions were paid since the request.": "دُفعت بعض العمولات منذ تقديم الطلب.",
    "Unknown request type.": "نوع الطلب غير معروف.",
    "Please state the reason for this request.": "يرجى ذكر سبب هذا الطلب.",
    "You can't file a request whose money goes to your own account.": "لا يمكنك تقديم طلب تذهب أمواله إلى حسابك الخاص.",
    "A request must be approved by a different staff member.": "يجب أن يعتمد الطلبَ موظفٌ آخر.",
    "You can't approve a request whose money goes to your own account.": "لا يمكنك اعتماد طلب تذهب أمواله إلى حسابك الخاص.",
    "Please state why the request is rejected.": "يرجى ذكر سبب رفض الطلب.",
    "Use cancel to withdraw your own request.": "استخدم الإلغاء لسحب طلبك.",
    "Only the staff member who filed it can cancel it.": "لا يلغي الطلبَ إلا الموظف الذي قدّمه.",

    # ---- Document archive ------------------------------------------------------------------- #
    "Sumsub API keys are not configured.": "مفاتيح Sumsub API غير مُعدّة.",
}


def _bank_line_patterns() -> list[tuple[re.Pattern, str]]:
    """Statement import errors: up to five "Line N: Not a date / Not an amount: value" joined by "; ".
    Five-line forms first (a shorter form would also match a longer message); per count, lines of one
    kind first, then a mixed form."""
    kinds = (("a date", "تاريخ غير صالح"), ("an amount", "مبلغ غير صالح"))
    out = []
    for k in range(5, 0, -1):
        for en, ar in (*kinds, (r"(?:a date|an amount)", "قيمة غير صالحة (تاريخ أو مبلغ)")):
            if k == 1 and en.startswith("(?:"):
                continue
            rx = "; ".join(rf"Line (?P<n{i}>\d+): Not {en}: ?(?P<v{i}>.*?)" for i in range(k))
            tpl = "؛ ".join(rf"السطر \g<n{i}>: {ar}: \g<v{i}>" for i in range(k))
            out.append((re.compile(rx), tpl))
    return out


def _status_patterns() -> list[tuple[re.Pattern, str]]:
    """Messages that quote a withdrawal status (from the payouts service)."""
    out = []
    for s, ar in _MONEY_STATUS.items():
        out += [
            (re.compile(rf"(?P<ref>\S+) is {s}, not pending\."),
             rf"عملية السحب \g<ref> في حالة «{ar}» وليست قيد الانتظار."),
            (re.compile(rf"(?P<ref>\S+) is {s}; it can't be completed\."),
             rf"عملية السحب \g<ref> في حالة «{ar}»؛ لا يمكن إكمالها."),
            (re.compile(rf"(?P<ref>\S+) is {s}; a paid-out withdrawal can't be failed\."),
             rf"عملية السحب \g<ref> في حالة «{ar}»؛ لا يمكن تسجيل سحب مدفوع كفاشل."),
        ]
    return out


# (compiled regex matching the whole English message, Arabic template using \g<name> groups)
PATTERNS: list[tuple[re.Pattern, str]] = [
    # ---- Bank statement import -------------------------------------------------------------- #
    *_bank_line_patterns(),
    (re.compile(r"Not an amount: ?(?P<v>.*)"), r"مبلغ غير صالح: \g<v>"),
    (re.compile(r"Withdrawal (?P<w>\S+) paid out (?P<a>[\d.]+) USD and (?P<u>[\d.]+) USD of it is already marked as "
                r"paying other commissions, so it cannot cover (?P<c>[\d.]+) USD\."),
     r"عملية السحب \g<w> صرفت \g<a> دولار، منها \g<u> دولار مسجّلة لعمولات أخرى، فلا تكفي لتغطية \g<c> دولار."),
    (re.compile(r"The broker's completed withdrawals paid out (?P<a>[\d.]+) USD and (?P<u>[\d.]+) USD of commissions "
                r"are already paid, so (?P<c>[\d.]+) USD more cannot be marked paid\."),
     r"سحوبات الوسيط المكتملة صرفت \g<a> دولار، والمصروف من العمولات \g<u> دولار، فلا يمكن تسجيل \g<c> دولار أخرى كمصروفة."),
    (re.compile(r"The withdrawal is no longer completed\."), r"عملية السحب لم تعد مكتملة."),
    (re.compile(r"Some commissions no longer exist\."), r"بعض العمولات لم تعد موجودة."),
    (re.compile(r"Commission (?P<c>\S+) accrued after withdrawal (?P<w>\S+) was paid out, so that withdrawal did "
                r"not pay it\."),
     r"العمولة \g<c> استُحقت بعد صرف عملية السحب \g<w>، فلم تكن هذه العملية هي التي صرفتها."),
    (re.compile(r"Some of its properties are linked to another developer account: (?P<names>.*)\. "
                r"Change them first, or choose that developer\."),
     r"بعض عقاراته مرتبطة بحساب مطور آخر: \g<names>. غيّرها أولاً، أو اختر ذلك المطور."),
    (re.compile(r"Not a date: ?(?P<v>.*)"), r"تاريخ غير صالح: \g<v>"),
    (re.compile(r"At most (?P<n>[\d,]+) lines per file\."), r"الحد الأقصى \g<n> سطر لكل ملف."),

    # ---- Exports ---------------------------------------------------------------------------- #
    (re.compile(r"(?P<total>[\d,]+) rows match — narrow the filters to (?P<max>[\d,]+) rows or fewer\."),
     r"عدد الصفوف المطابقة \g<total> — ضيّق عوامل التصفية إلى \g<max> صف أو أقل."),

    # ---- Approvals -------------------------------------------------------------------------- #
    (re.compile(r"The wallet holds \$(?P<current>-?[\d,]+(?:\.\d+)?); a \$(?P<amount>[\d,]+(?:\.\d+)?) "
                r"debit would make it negative\."),
     r"رصيد المحفظة \g<current> دولار، وخصم \g<amount> دولار سيجعل رصيدها سالباً."),
    (re.compile(r"Commission (?P<ref>\S+) is already approved\."), r"العمولة \g<ref> معتمدة بالفعل."),
    (re.compile(r"Commission (?P<ref>\S+) is already paid\."), r"العمولة \g<ref> مدفوعة بالفعل."),
    (re.compile(r"Commission (?P<ref>\S+) is already accrued\."), r"العمولة \g<ref> في حالة «مستحقة» بالفعل."),
    (re.compile(r"Commission (?P<ref>\S+) is already (?P<status>.+)\."), r"العمولة \g<ref> في حالة «\g<status>» بالفعل."),
    (re.compile(r"This deposit is already (?P<status>.+)\."), r"هذا الإيداع في حالة «\g<status>» بالفعل."),
    (re.compile(r"This withdrawal is already (?P<status>.+)\."), r"عملية السحب هذه في حالة «\g<status>» بالفعل."),
    (re.compile(r"This request is already (?P<status>.+)\."), r"هذا الطلب في حالة «\g<status>» بالفعل."),
    *_status_patterns(),
    (re.compile(r"(?P<field>\w+) must be a number\."), r"يجب أن تكون قيمة الحقل \g<field> رقماً."),
    (re.compile(r"(?P<field>\w+) must be positive\."), r"يجب أن تكون قيمة الحقل \g<field> أكبر من صفر."),

    # ---- Roles / access --------------------------------------------------------------------- #
    (re.compile(r"Your role does not allow this \((?P<cap>[^()]+)\)\."), r"صلاحيات دورك لا تسمح بذلك (\g<cap>)."),
    (re.compile(r"(?P<cap>\w+): unknown level (?P<level>.*)\."), r"\g<cap>: مستوى صلاحية غير معروف \g<level>."),

    # ---- Reporting / schedules -------------------------------------------------------------- #
    (re.compile(r"(?P<email>.+?) is not a Control Center staff member — reports are sent to staff only\."),
     r"\g<email> ليس من موظفي مركز التحكم — تُرسَل التقارير إلى الموظفين فقط."),
    (re.compile(r"(?P<email>.+?) cannot receive Control Center files\."),
     r"لا يمكن لـ \g<email> استلام ملفات مركز التحكم."),
    (re.compile(r"Choose the (?P<subject>.+) for this statement\."), r"اختر \g<subject> لهذا الكشف."),
    (re.compile(r"Unknown KPI: (?P<codes>.+)"), r"مؤشر أداء غير معروف: \g<codes>"),
    (re.compile(r"Unknown check: (?P<kinds>.+)"), r"فحص غير معروف: \g<kinds>"),

    # ---- Projects / owners ------------------------------------------------------------------ #
    (re.compile(r"Owners' shares would exceed 100 % \(others hold (?P<others>[\d.,]+) %\)\."),
     r"ستتجاوز حصص المالكين 100 % (يملك الآخرون \g<others> %)."),

    # ---- Document archive / raw input -------------------------------------------------------- #
    (re.compile(r"Sumsub returned HTTP (?P<code>\d+)\."), r"أعادت Sumsub رمز الاستجابة HTTP \g<code>."),
    (re.compile(r"invalid literal for int\(\) with base 10: (?P<v>.*)"),
     r"قيمة غير صالحة (يجب أن تكون عدداً صحيحاً): \g<v>"),
]


def translate(text: str) -> str:
    if not isinstance(text, str) or not text:
        return text
    t = text.strip()
    if t in EXACT:
        return EXACT[t]
    for rx, tpl in PATTERNS:
        m = rx.fullmatch(t)
        if m:
            return m.expand(tpl)
    return text


def translate_data(data):
    """Translate every string inside an error payload (dict / list / str), keeping its shape."""
    if isinstance(data, str):
        return translate(data)
    if isinstance(data, list):
        return [translate_data(x) for x in data]
    if isinstance(data, dict):
        return {k: translate_data(v) for k, v in data.items()}
    return data


# The registers (M17–M20) keep their own messages beside their code; merged here so one translate() serves all.
def _merge_registers():
    from apps.registers import messages_ar as reg

    EXACT.update(reg.EXACT)
    PATTERNS.extend(reg.PATTERNS)


_merge_registers()
