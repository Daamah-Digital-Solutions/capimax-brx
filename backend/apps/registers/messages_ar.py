"""Arabic for the registers' API messages (validation errors and refusals), merged into the Control
Center's `messages_ar` so every error response of the registers reads in the reader's language."""
from __future__ import annotations

import re

from .access import ACTION_NAMES, SECTION_NAMES

EXACT: dict[str, str] = {
    # ---- input -------------------------------------------------------------------------------- #
    "Enter the provider name.": "أدخل اسم المزود.",
    "Enter the service name.": "أدخل اسم الخدمة.",
    "Enter the asset name.": "أدخل اسم الأصل.",
    "Enter the description.": "أدخل الوصف.",
    "Enter the English name.": "أدخل الاسم بالإنجليزية.",
    "Enter the title.": "أدخل العنوان.",
    "Enter the definition en.": "أدخل التعريف بالإنجليزية.",
    "Enter the definition ar.": "أدخل التعريف بالعربية.",
    "Enter an amount.": "أدخل مبلغاً.",
    "Enter a number.": "أدخل رقماً.",
    "The amount cannot be negative.": "لا يمكن أن يكون المبلغ سالباً.",
    "The amount is too large.": "المبلغ كبير جداً.",
    "Choose a date (YYYY-MM-DD).": "اختر تاريخاً (سنة-شهر-يوم).",
    "Use the date format YYYY-MM-DD.": "استخدم صيغة التاريخ سنة-شهر-يوم (YYYY-MM-DD).",
    "Choose a value.": "اختر قيمة.",
    "Choose one of the listed values.": "اختر إحدى القيم المدرجة.",
    "Use a currency code such as USD, EUR or AED.": "استخدم رمز عملة مثل USD أو EUR أو AED.",
    "Choose from the list.": "اختر من القائمة.",
    "Unknown record.": "سجل غير معروف.",
    "Choose a staff member.": "اختر موظفاً.",
    "This name is already in the list.": "هذا الاسم موجود في القائمة بالفعل.",
    "Enter a whole number.": "أدخل عدداً صحيحاً.",
    "No record has this reference.": "لا يوجد سجل بهذا المرجع.",
    "Enter a valid e-mail address.": "أدخل بريداً إلكترونياً صحيحاً.",
    "The end date is before the start date.": "تاريخ الانتهاء قبل تاريخ البدء.",
    "The end of the period is before its start.": "نهاية الفترة قبل بدايتها.",
    # ---- providers, prices, fees -------------------------------------------------------------- #
    "A provider with this name is already in the register.": "يوجد مزود بهذا الاسم في السجل بالفعل.",
    "This provider already has a service with this name.": "لدى هذا المزود خدمة بهذا الاسم بالفعل.",
    "A percentage cannot exceed 100.": "لا يمكن أن تتجاوز النسبة 100.",
    "A price already takes effect on this date — change that one instead.":
        "يوجد سعر يسري من هذا التاريخ بالفعل — عدّله بدلاً من ذلك.",
    "This price is in force for recorded fees — add a new price with a later date instead.":
        "هذا السعر سارٍ على رسوم مسجلة — أضف سعراً جديداً بتاريخ لاحق بدلاً من حذفه.",
    "This service belongs to another provider.": "هذه الخدمة تابعة لمزود آخر.",
    "A charge cannot be negative — record a refund or a reversal instead.":
        "لا يمكن أن يكون الرسم سالباً — سجّل استرداداً أو عكساً بدلاً من ذلك.",
    "Gross amount minus the fee must equal the net amount received.":
        "يجب أن يساوي المبلغ الإجمالي ناقص الرسم صافي المبلغ المستلم.",
    "Enter the date it was paid.": "أدخل تاريخ السداد.",
    "Choose a fee of the same provider.": "اختر رسماً للمزود نفسه.",
    "Choose the fee this reverses.": "اختر الرسم الذي يعكسه هذا القيد.",
    "This fee is already booked as an expense.": "هذا الرسم مسجل كمصروف بالفعل.",
    "Only a charge can be booked as an expense.": "يُسجَّل كمصروف الرسمُ المحصَّل فقط.",
    "A fee read from the gateway keeps its amounts; record a refund or a reversal instead.":
        "الرسم المقروء من البوابة تبقى مبالغه كما هي؛ سجّل استرداداً أو عكساً بدلاً من ذلك.",
    "Save the file as CSV (UTF-8).": "احفظ الملف بصيغة CSV (UTF-8).",
    "The file needs at least the columns provider, date and amount — download the template.":
        "يحتاج الملف على الأقل إلى أعمدة المزود والتاريخ والمبلغ — نزّل النموذج.",
    "Choose a CSV file.": "اختر ملف CSV.",
    "The file is larger than 5 MB.": "حجم الملف أكبر من 5 ميجابايت.",
    # ---- technical assets ----------------------------------------------------------------------- #
    "Enter whole numbers of days, e.g. 30, 15, 7.": "أدخل أعداداً صحيحة من الأيام، مثل 30، 15، 7.",
    "Each reminder is between 1 and 365 days before the date.": "كل تذكير بين يوم واحد و365 يوماً قبل الموعد.",
    "This looks like a password or a secret key. Keep secrets in the password vault and write here only where they are kept and who may open them.":
        "يبدو هذا ككلمة مرور أو مفتاح سري. احفظ الأسرار في خزنة كلمات المرور واكتب هنا مكان حفظها ومن يحق له فتحها فقط.",
    "Enter the new renewal date or the new end date.": "أدخل تاريخ التجديد الجديد أو تاريخ الانتهاء الجديد.",
    "The new date must be after the renewal.": "يجب أن يكون التاريخ الجديد بعد التجديد.",
    "Say why it was cancelled.": "اذكر سبب الإلغاء.",
    "Describe what was done.": "صف ما تم.",
    # ---- expenses ------------------------------------------------------------------------------ #
    "Enter an amount above zero.": "أدخل مبلغاً أكبر من صفر.",
    "The total cannot be less than what has already been paid.": "لا يمكن أن يقل الإجمالي عما سُدد بالفعل.",
    "List up to 20 parts.": "أدرج 20 جزءاً كحد أقصى.",
    "Say on what basis the expense is shared (e.g. by revenue, by users, equally).":
        "اذكر أساس توزيع المصروف (مثل: حسب الإيرادات، حسب المستخدمين، بالتساوي).",
    "Each part needs a platform or entity and a share.": "كل جزء يحتاج إلى منصة أو كيان وإلى حصة.",
    "Give every part as a percentage, or every part as an amount.": "أدخل كل الأجزاء كنسب مئوية، أو كلها كمبالغ.",
    "Choose a category.": "اختر تصنيفاً.",
    "Could not number the expense — try again.": "تعذّر ترقيم المصروف — حاول مرة أخرى.",
    "A rejected or cancelled expense cannot be changed — create a new one.":
        "لا يمكن تعديل مصروف مرفوض أو ملغى — أنشئ مصروفاً جديداً.",
    "Give the reason for the correction.": "اذكر سبب التصحيح.",
    "Only a draft is sent for review.": "تُرسل المسودة فقط للمراجعة.",
    "Choose a category before sending it for review.": "اختر تصنيفاً قبل إرساله للمراجعة.",
    "Only an expense under review can be approved.": "يُعتمد المصروف قيد المراجعة فقط.",
    "Give the reason for the rejection.": "اذكر سبب الرفض.",
    "Your role cannot reject expenses.": "دورك لا يملك رفض المصروفات.",
    "Only an expense under review can be rejected.": "يُرفض المصروف قيد المراجعة فقط.",
    "Your role cannot return expenses.": "دورك لا يملك إعادة المصروفات للتعديل.",
    "Only an expense under review can be returned to draft.": "يُعاد المصروف قيد المراجعة فقط إلى المسودة.",
    "Give the reason for the cancellation.": "اذكر سبب الإلغاء.",
    "This expense can no longer be cancelled.": "لم يعد ممكناً إلغاء هذا المصروف.",
    "Payments were recorded against it — reverse them first.": "سُجلت عليه دفعات — اعكسها أولاً.",
    "Only a role that approves expenses can cancel an approved one.": "يلغي المصروفَ المعتمد دورٌ يعتمد المصروفات فقط.",
    "Only an approved expense is paid.": "يُسدَّد المصروف المعتمد فقط.",
    "A payment cannot be dated in the future.": "لا يمكن أن يكون تاريخ الدفعة في المستقبل.",
    "Only a role that approves expenses can reverse a payment.": "يعكس الدفعةَ دورٌ يعتمد المصروفات فقط.",
    "Give the reason for reversing the payment.": "اذكر سبب عكس الدفعة.",
    "Unknown payment.": "دفعة غير معروفة.",
    "The end date is before the next date.": "تاريخ الانتهاء قبل التاريخ التالي.",
    "Enter a whole number of days.": "أدخل عدداً صحيحاً من الأيام.",
    "Your role cannot approve expenses.": "دورك لا يملك اعتماد المصروفات.",
    "The person who entered or requested this expense cannot approve it.": "من أدخل هذا المصروف أو طلبه لا يعتمده.",
    "The lower limit cannot be negative.": "لا يمكن أن يكون الحد الأدنى سالباً.",
    "The upper limit is below the lower limit.": "الحد الأعلى أقل من الحد الأدنى.",
    "Choose the roles that approve this range.": "اختر الأدوار التي تعتمد هذا النطاق.",
    "This range overlaps another rule — each amount has one rule.": "هذا النطاق يتداخل مع قاعدة أخرى — لكل مبلغ قاعدة واحدة.",
    "Only the general manager sets the approval limits.": "يحدد حدود الاعتماد المدير العام فقط.",
    # ---- rights --------------------------------------------------------------------------------- #
    "The expiry date is before the start date.": "تاريخ الانتهاء قبل تاريخ البدء.",
    "Choose document types from the list.": "اختر أنواع المستندات من القائمة.",
    "Only a draft (or a record returned by the reviewer) is sent for review.":
        "تُرسل للمراجعة المسودةُ فقط (أو السجل الذي أعاده المراجع).",
    "Your role cannot review rights records.": "دورك لا يملك مراجعة سجلات الحقوق.",
    "Only a record pending review is approved or returned.": "يُعتمد أو يُعاد السجل الذي بانتظار المراجعة فقط.",
    "The person who entered this record cannot review it.": "من أدخل هذا السجل لا يراجعه.",
    "Say what needs to be corrected.": "اذكر ما يحتاج إلى تصحيح.",
    "Choose the records to include (up to 200).": "اختر السجلات المطلوب تضمينها (حتى 200).",
    "None of the chosen records has a document to include.": "لا يوجد في السجلات المختارة مستند لتضمينه.",
    # ---- documents ------------------------------------------------------------------------------ #
    "The file could not be scanned for viruses right now — try again in a few minutes.":
        "تعذّر فحص الملف من الفيروسات الآن — حاول مرة أخرى بعد دقائق.",
    "Choose a file.": "اختر ملفاً.",
    "Upload a PDF, an image (JPG, PNG, WebP), a Word or Excel file (DOCX, XLSX), or a CSV / text file.":
        "ارفع ملف PDF أو صورة (JPG أو PNG أو WebP) أو ملف Word أو Excel (DOCX أو XLSX) أو ملف CSV / نصي.",
    "The file is larger than 20 MB.": "حجم الملف أكبر من 20 ميجابايت.",
    "The file is empty.": "الملف فارغ.",
    "The file's content does not match its type (or it contains macros).": "محتوى الملف لا يطابق نوعه (أو يحتوي على وحدات ماكرو).",
    "The file was blocked: a threat was found in it.": "تم حظر الملف: عُثر فيه على تهديد.",
    "This exact file is already attached to this record.": "هذا الملف نفسه مرفق بهذا السجل بالفعل.",
    "Choose a current document of this record to replace.": "اختر مستنداً حالياً من هذا السجل لاستبداله.",
    "A withdrawn document is not reviewed.": "المستند المسحوب لا يُراجع.",
    "The person who uploaded this document cannot approve it.": "من رفع هذا المستند لا يعتمده.",
    "Say why it is rejected.": "اذكر سبب الرفض.",
    "Give the reason for withdrawing it.": "اذكر سبب السحب.",
    "Unknown kind of record.": "نوع سجل غير معروف.",
    "The document already belongs to this record.": "المستند تابع لهذا السجل بالفعل.",
    "The file is missing.": "الملف غير موجود.",
    # ---- alerts, settings, permissions ---------------------------------------------------------- #
    "Choose done or dismissed.": "اختر: منجز أو مستبعد.",
    "Your role has no access to the registers.": "دورك لا يملك صلاحية على السجلات.",
    "Your role cannot edit the registers' lists.": "دورك لا يملك تعديل قوائم السجلات.",
    "Your role cannot run the register checks.": "دورك لا يملك تشغيل فحوص السجلات.",
    "Only the general manager changes the registers' settings.": "يغيّر إعدادات السجلات المدير العام فقط.",
    "Only the general manager manages the registers' permissions.": "يدير صلاحيات السجلات المدير العام فقط.",
    "Unknown role.": "دور غير معروف.",
    "The general manager always has full access.": "للمدير العام كل الصلاحيات دائماً.",
    "matrix must be an object.": "يجب أن تكون مصفوفة الصلاحيات كائناً.",
    "Choose accrual or cash.": "اختر أساس الاستحقاق أو الأساس النقدي.",
}

PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"Keep it under (?P<n>\d+) characters\."), r"لا يتجاوز \g<n> حرفاً."),
    (re.compile(r"Enter the (?P<f>[a-z ]+)\."), r"أدخل \g<f>."),
    (re.compile(r"This fee is already recorded \((?P<ref>.+)\) — the same source reference is never counted twice\."),
     r"هذا الرسم مسجل بالفعل (\g<ref>) — المرجع نفسه لا يُحتسب مرتين."),
    (re.compile(r"Part (?P<n>\d+): choose a platform or a legal entity\."), r"الجزء \g<n>: اختر منصة أو كياناً قانونياً."),
    (re.compile(r"Part (?P<n>\d+): enter a percentage or an amount\."), r"الجزء \g<n>: أدخل نسبة أو مبلغاً."),
    (re.compile(r"The parts add up to (?P<p>[\d.]+) % — they must add up to 100 %\."),
     r"مجموع الأجزاء \g<p> % — ويجب أن يساوي 100 %."),
    (re.compile(r"The parts add up to (?P<a>[\d.]+) (?P<c>[A-Z]+) — they must add up to the expense total \((?P<t>[\d.]+) [A-Z]+\)\."),
     r"مجموع الأجزاء \g<a> \g<c> — ويجب أن يساوي إجمالي المصروف (\g<t> \g<c>)."),
    (re.compile(r"No exchange rate for (?P<c>[A-Z]+) on or before (?P<d>[\d-]+) — add one in Exchange rates so the approval limit can be applied\."),
     r"لا يوجد سعر صرف لـ \g<c> في \g<d> أو قبله — أضفه في أسعار الصرف ليُطبَّق حد الاعتماد."),
    (re.compile(r"An expense of this amount is approved by: (?P<r>.+)\."), r"يعتمد المصروف بهذا المبلغ: \g<r>."),
    (re.compile(r"Only (?P<a>[\d.]+) (?P<c>[A-Z]+) remains to be paid\."), r"المتبقي للسداد \g<a> \g<c> فقط."),
]

# "Your role has no 'Approve' permission in Expenses & documents." — one per action and register
for _a, (_a_en, _a_ar) in ACTION_NAMES.items():
    for _s, (_s_en, _s_ar) in SECTION_NAMES.items():
        EXACT[f"Your role has no '{_a_en}' permission in {_s_en}."] = f"دورك لا يملك صلاحية «{_a_ar}» في {_s_ar}."
