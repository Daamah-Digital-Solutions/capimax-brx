"""Dictionary text for the datasets in datasets/history.py (M14-C1).

The meaning of the history records — snapshots and their rows, the data & KPI dictionary itself,
approved reports and their later corrections, exchange rates and funding packs — read from the code
that writes them (snapshots.py, history.py, api/history.py, fx.py, api/finance.py, api/funding.py)."""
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


DATASETS = {
    "approved_reports": (
        "One row per report frozen at approval by a staff member with approval rights — a library report, a saved "
        "template or a dashboard — with its exact figures, a PDF copy, and the corrections recorded against it later.",
        "صف لكل تقرير جُمّد عند اعتماده من موظف يملك صلاحية الاعتماد — تقرير من المكتبة، أو قالب محفوظ، أو لوحة "
        "مؤشرات — مع أرقامه كما هي ونسخة PDF منه والتصحيحات المسجلة عليه لاحقاً.",
    ),
    "report_corrections": (
        "One row per correction recorded against an approved report: the figure, its value as approved, the "
        "corrected value and why, with its audit trail entry; the approved report itself never changes.",
        "صف لكل تصحيح سُجّل على تقرير معتمد: الرقم المعني وقيمته كما اعتُمد والقيمة المصححة وسبب التصحيح، مع "
        "قيده في سجل التدقيق؛ ولا يتغير التقرير المعتمد نفسه أبداً.",
    ),
    "funding_packs": (
        "One row per funding and acquisition pack prepared for a period — internal and external PDF reports with "
        "supporting tables — from draft to approval; an approved pack is frozen and never rebuilt.",
        "صف لكل حزمة تمويل واستحواذ أُعدّت عن فترة — تقريرا PDF داخلي وخارجي مع الجداول الداعمة — من المسودة "
        "حتى الاعتماد؛ والحزمة المعتمدة مجمّدة ولا يُعاد إعدادها أبداً.",
    ),
}

FIELDS = {
    # ------------------------------------------------------------------ snapshots
    "snapshots.ref": _ref("SNP", "snapshot", "للّقطة"),
    "snapshots.as_of": (
        "When the snapshot was taken (UTC) — the daily one just after midnight, closing the previous day; for a "
        "month end rebuilt afterwards, 00:00 on the 1st of the month.",
        "وقت التقاط اللقطة (بتوقيت UTC) — واللقطة اليومية تُلتقط بعد منتصف الليل بقليل فتُقفل اليوم السابق؛ "
        "وللقطة نهاية الشهر المعاد بناؤها لاحقاً الساعة 00:00 من أول الشهر.",
    ),
    "snapshots.kind": (
        "Daily (taken automatically after midnight UTC), month end (the one taken on the 1st, closing the previous "
        "month, or one rebuilt afterwards) or manual (taken on demand by a staff member).",
        "يومية (تُلتقط تلقائياً بعد منتصف الليل بتوقيت UTC)، أو نهاية الشهر (اللقطة الملتقطة في أول الشهر فتُقفل "
        "الشهر السابق، أو لقطة أُعيد بناؤها لاحقاً)، أو يدوية (التقطها أحد الموظفين عند الطلب).",
    ),
    "snapshots.balances": (
        "Money available in client wallets at that moment, in US dollars, test accounts excluded; money held for "
        "withdrawals requested but not yet paid out is not part of it.",
        "الأموال المتاحة في محافظ العملاء في تلك اللحظة بالدولار الأمريكي، دون حسابات الاختبار؛ ولا تدخل فيها "
        "الأموال المحجوزة لسحوبات طُلبت ولم تُصرف بعد.",
        "The sum of the wallet balances kept in the snapshot, test accounts left out; for a rebuilt month end, each "
        "wallet's ledger credits less debits recorded up to 00:00 on the 1st.",
        "مجموع أرصدة المحافظ المحفوظة في اللقطة دون حسابات الاختبار؛ وفي لقطة نهاية الشهر المعاد بناؤها: إجمالي "
        "الإضافات ناقص الخصومات في دفتر كل محفظة حتى الساعة 00:00 من أول الشهر.",
    ),
    "snapshots.holdings_units": (
        "How many property units clients held in active holdings at that moment, test accounts and test properties "
        "excluded; blank for a rebuilt month end, whose holdings cannot be rebuilt exactly.",
        "عدد وحدات العقارات التي كان العملاء يملكونها في حيازات نشطة في تلك اللحظة، دون حسابات الاختبار وعقارات "
        "الاختبار؛ ويكون فارغاً للقطة نهاية الشهر المعاد بناؤها لأن حيازاتها لا يمكن إعادة بنائها بدقة.",
        "The sum of the units of every active holding kept in the snapshot, test accounts and test properties left "
        "out.",
        "مجموع وحدات كل حيازة نشطة محفوظة في اللقطة، دون حسابات الاختبار وعقارات الاختبار.",
    ),
    "snapshots.arrears": (
        "What was overdue on installment plans at that moment — each late installment with its fee — in US dollars, "
        "test accounts and test properties excluded.",
        "المبالغ المتأخرة على خطط التقسيط في تلك اللحظة — كل قسط متأخر مع رسومه — بالدولار الأمريكي، دون حسابات "
        "الاختبار وعقارات الاختبار.",
        "The sum of amount plus fee of every unpaid installment of an active plan whose due date had passed on the "
        "snapshot date, test accounts and test properties left out; for a rebuilt month end, installments of plans "
        "started by then that were still unpaid at 00:00 on the 1st.",
        "مجموع مبلغ القسط مع رسومه لكل قسط غير مسدد في خطة نشطة مرّ تاريخ استحقاقه في تاريخ اللقطة، دون حسابات "
        "الاختبار وعقارات الاختبار؛ وفي لقطة نهاية الشهر المعاد بناؤها: أقساط الخطط التي بدأت حتى ذلك الوقت وكانت "
        "غير مسددة الساعة 00:00 من أول الشهر.",
    ),
    "snapshots.outstanding": (
        "What was still to be paid on installment plans and not yet due at that moment — each installment with its "
        "fee — in US dollars, test accounts and test properties excluded.",
        "المبالغ المتبقية على خطط التقسيط ولم يحن استحقاقها في تلك اللحظة — كل قسط مع رسومه — بالدولار الأمريكي، "
        "دون حسابات الاختبار وعقارات الاختبار.",
        "The sum of amount plus fee of every unpaid installment of an active plan not yet due on the snapshot date, "
        "test accounts and test properties left out; for a rebuilt month end, installments of plans started by then "
        "that were still unpaid at 00:00 on the 1st.",
        "مجموع مبلغ القسط مع رسومه لكل قسط غير مسدد في خطة نشطة لم يحن تاريخ استحقاقه في تاريخ اللقطة، دون "
        "حسابات الاختبار وعقارات الاختبار؛ وفي لقطة نهاية الشهر المعاد بناؤها: أقساط الخطط التي بدأت حتى ذلك الوقت "
        "وكانت غير مسددة الساعة 00:00 من أول الشهر.",
    ),
    "snapshots.lp_balances": (
        "The liquidity providers' balances at that moment, in US dollars, test accounts excluded.",
        "أرصدة مزودي السيولة في تلك اللحظة بالدولار الأمريكي، دون حسابات الاختبار.",
        "The sum of the provider balances kept in the snapshot, test accounts left out; for a rebuilt month end, "
        "each provider's ledger up to 00:00 on the 1st.",
        "مجموع أرصدة مزودي السيولة المحفوظة في اللقطة دون حسابات الاختبار؛ وفي لقطة نهاية الشهر المعاد بناؤها: "
        "دفتر كل مزود حتى الساعة 00:00 من أول الشهر.",
    ),
    "snapshots.rows": (
        "How many records the snapshot keeps — wallet balances, holdings, installments and provider balances — test records left out, as in its money totals.",
        "عدد السجلات التي تحفظها اللقطة — أرصدة المحافظ والحيازات والأقساط وأرصدة مزودي السيولة — دون سجلات الاختبار، كما في إجماليات المبالغ.",
        "The count of the records kept in the snapshot when it was taken, test accounts and test properties left out (a snapshot taken before this was recorded shows all its records).",
        "عدد السجلات المحفوظة في اللقطة وقت التقاطها، دون حسابات الاختبار وعقاراته (اللقطة الأقدم من تسجيل ذلك تُظهر كل سجلاتها).",
    ),
    "snapshots.reconstructed": (
        "Yes for a month end rebuilt afterwards from the dated records, for a month before snapshots were taken — "
        "not a snapshot taken at the time; its holdings are unavailable.",
        "نعم للقطة نهاية شهر أُعيد بناؤها لاحقاً من السجلات المؤرخة عن شهر سبق بدء التقاط اللقطات — وليست لقطة "
        "التُقطت في وقتها؛ وحيازاتها غير متاحة.",
    ),
    # ------------------------------------------------------------------ snapshot rows
    "snapshot_rows.snapshot": (
        "The snapshot the record belongs to, named by the day whose close it holds — a run just after midnight "
        "closes the day before; a rebuilt month end says so, a manual reading gives the time it was taken.",
        "اللقطة التي ينتمي إليها السجل، مسمّاة باليوم الذي تحفظ إقفاله — التشغيل بعد منتصف الليل مباشرةً يُقفل اليوم "
        "السابق؛ ونهاية الشهر المعاد بناؤها تذكر ذلك، والقراءة اليدوية تذكر وقت أخذها.",
    ),
    "snapshot_rows.subject": (
        "What the record is: a wallet balance, a holding, an installment in arrears, an installment not yet due, or "
        "a liquidity provider's balance.",
        "طبيعة السجل: رصيد محفظة، أو حيازة، أو قسط متأخر، أو قسط لم يستحق بعد، أو رصيد مزود سيولة.",
    ),
    "snapshot_rows.party": (
        "The e-mail of the account the record belongs to — the wallet owner, the holder, the plan's holder or the "
        "liquidity provider; blank when the account is no longer linked.",
        "البريد الإلكتروني للحساب الذي يعود إليه السجل — صاحب المحفظة، أو صاحب الحيازة، أو صاحب خطة التقسيط، أو "
        "مزود السيولة؛ ويكون فارغاً إذا لم يعد الحساب مرتبطاً.",
    ),
    "snapshot_rows.property": (
        "The property of a holding or an installment, by name; blank for wallet and provider balances.",
        "عقار الحيازة أو القسط باسمه؛ ويكون فارغاً لأرصدة المحافظ ومزودي السيولة.",
    ),
    "snapshot_rows.units": (
        "The units held, on holding records; zero on every other record. A total is shown only for one snapshot's "
        "records of one type.",
        "عدد الوحدات المملوكة في سجلات الحيازة؛ ويكون صفراً في كل السجلات الأخرى. يظهر المجموع فقط لسجلات لقطة "
        "واحدة من نوع واحد.",
    ),
    "snapshot_rows.amount": (
        "The record's amount in US dollars: the wallet or provider balance, the holding's value at the unit price on "
        "the snapshot date, or the installment with its fee. A total is shown only for one snapshot's records of "
        "one type — never balances of several days, or a balance added to a holding's value.",
        "مبلغ السجل بالدولار الأمريكي: رصيد المحفظة أو مزود السيولة، أو قيمة الحيازة بسعر الوحدة في تاريخ "
        "اللقطة، أو القسط مع رسومه. يظهر المجموع فقط لسجلات لقطة واحدة من نوع واحد — لا أرصدة عدة أيام، ولا رصيد "
        "مضاف إلى قيمة حيازة.",
    ),
    "snapshot_rows.reserved": (
        "Money held in the wallet for withdrawals requested but not yet paid out, in US dollars, kept apart from "
        "the balance; blank on other records and on rebuilt month ends.",
        "الأموال المحجوزة في المحفظة لسحوبات طُلبت ولم تُصرف بعد بالدولار الأمريكي، وهي منفصلة عن الرصيد؛ وتكون "
        "فارغة في السجلات الأخرى وفي لقطات نهاية الشهر المعاد بناؤها.",
        "Read from what the snapshot kept with each wallet balance when it was taken.",
        "تُقرأ مما حفظته اللقطة مع كل رصيد محفظة عند التقاطها.",
    ),
    "snapshot_rows.due_date": (
        "The installment's due date, on installment records (in arrears or not yet due); blank on other records.",
        "تاريخ استحقاق القسط في سجلات الأقساط (المتأخرة أو التي لم تستحق بعد)؛ ويكون فارغاً في السجلات الأخرى.",
        "Read from the installment's details kept in the snapshot when it was taken.",
        "يُقرأ من بيانات القسط المحفوظة في اللقطة عند التقاطها.",
    ),
    "snapshot_rows.days_overdue": (
        "How many days the installment was overdue on the snapshot date, on records in arrears; blank on other "
        "records.",
        "عدد أيام تأخر القسط في تاريخ اللقطة في سجلات المتأخرات؛ ويكون فارغاً في السجلات الأخرى.",
        "The snapshot date less the installment's due date, in days, kept when the snapshot was taken.",
        "تاريخ اللقطة ناقص تاريخ استحقاق القسط بالأيام، ويُحفظ عند التقاط اللقطة.",
    ),
    "snapshot_rows.record": (
        "The internal identifier of the installment plan, holding or liquidity provider behind the record; blank for "
        "wallet balances.",
        "المعرّف الداخلي لخطة التقسيط أو الحيازة أو مزود السيولة الذي يخصه السجل؛ ويكون فارغاً لأرصدة المحافظ.",
    ),
    # ------------------------------------------------------------------ the dictionary itself
    "dictionary.kind": (
        "Whether the entry describes a data source, a field of a data source, or a KPI.",
        "هل يصف البند مصدر بيانات، أو حقلاً في مصدر بيانات، أو مؤشر أداء.",
    ),
    "dictionary.key": (
        "The entry's unique key, made of its type and the codes of its data source and field (or of the KPI); it "
        "stays the same for the same field.",
        "المفتاح الفريد للبند، ويتكون من نوعه ورمزي مصدر البيانات والحقل (أو رمز المؤشر)؛ ويبقى ثابتاً للحقل نفسه.",
    ),
    "dictionary.module": (
        "The Control Center module the entry belongs to, by its module number; every KPI belongs to M01, the "
        "executive management dashboard.",
        "وحدة مركز التحكم التي ينتمي إليها البند برقم الوحدة؛ وكل المؤشرات تنتمي إلى الوحدة M01، لوحة الإدارة التنفيذية.",
    ),
    "dictionary.name_en": (
        "The entry's name in English: the data source's name, the data source and field names joined by a dash, or "
        "the KPI's code and name.",
        "اسم البند بالإنجليزية: اسم مصدر البيانات، أو اسما مصدر البيانات والحقل تفصل بينهما شرطة، أو رمز المؤشر "
        "واسمه.",
    ),
    "dictionary.name_ar": (
        "The entry's name in Arabic: the data source's name, the data source and field names joined by a dash, or "
        "the KPI's code and name.",
        "اسم البند بالعربية: اسم مصدر البيانات، أو اسما مصدر البيانات والحقل تفصل بينهما شرطة، أو رمز المؤشر "
        "واسمه.",
    ),
    "dictionary.definition_en": (
        "What the entry means, in English: the system's text, or the wording written by staff, which a refresh then "
        "keeps.",
        "معنى البند بالإنجليزية: نص النظام، أو الصياغة التي كتبها الموظفون، وتبقى كما هي عند التحديث.",
    ),
    "dictionary.definition_ar": (
        "What the entry means, in Arabic: the system's text, or the wording written by staff, which a refresh then "
        "keeps.",
        "معنى البند بالعربية: نص النظام، أو الصياغة التي كتبها الموظفون، وتبقى كما هي عند التحديث.",
    ),
    "dictionary.source": (
        "Where the value comes from, in English: the data source's name and the technical name of the record it is "
        "read from, with the field for a stored value (for a KPI, its data source and module).",
        "مصدر القيمة بالإنجليزية: اسم مصدر البيانات والاسم التقني للسجل الذي تُقرأ منه، ومعه الحقل إذا كانت القيمة "
        "محفوظة (وللمؤشر: مصدر بياناته ووحدته).",
    ),
    "dictionary.source_ar": (
        "Where the value comes from, with the data source named in Arabic; the technical names of the record and "
        "field stay as they are.",
        "مصدر القيمة مع اسم مصدر البيانات بالعربية؛ وتبقى الأسماء التقنية للسجل والحقل كما هي.",
    ),
    "dictionary.method": (
        "How the value is obtained, in English: a stored value, the calculation that produces it, or the KPI's "
        "formula, with how the totals row adds it up where there is one; for a data source, live records and whether "
        "test data is left out.",
        "طريقة الحصول على القيمة بالإنجليزية: قيمة محفوظة، أو الحساب الذي ينتجها، أو معادلة المؤشر، مع طريقة "
        "جمعها في صف الإجمالي إن وُجد؛ ولمصدر البيانات: سجلات مباشرة مع بيان ما إذا كانت بيانات الاختبار مستبعدة.",
    ),
    "dictionary.method_ar": (
        "How the value is obtained, in Arabic: a stored value, the calculation that produces it, or the KPI's "
        "formula, with how the totals row adds it up where there is one; for a data source, live records and whether "
        "test data is left out.",
        "طريقة الحصول على القيمة بالعربية: قيمة محفوظة، أو الحساب الذي ينتجها، أو معادلة المؤشر، مع طريقة جمعها "
        "في صف الإجمالي إن وُجد؛ ولمصدر البيانات: سجلات مباشرة مع بيان ما إذا كانت بيانات الاختبار مستبعدة.",
    ),
    "dictionary.refresh": (
        "How often the value changes, in English: live (read from the records each time it is shown) for most "
        "entries; daily for snapshots, and with any taken by hand; with each nightly run for reconciliation runs and "
        "on-chain readings.",
        "عدد مرات تغيّر القيمة بالإنجليزية: مباشر (يُقرأ من السجلات في كل مرة يُعرض فيها) لمعظم البنود، ويومي "
        "للقطات ومع أي لقطة تؤخذ يدوياً، ومع كل تشغيل ليلي لتشغيلات المطابقة وقراءات البلوكشين.",
    ),
    "dictionary.refresh_ar": (
        "How often the value changes, in Arabic: live (read from the records each time it is shown) for most "
        "entries; daily for snapshots, and with any taken by hand; with each nightly run for reconciliation runs and "
        "on-chain readings.",
        "عدد مرات تغيّر القيمة بالعربية: مباشر (يُقرأ من السجلات في كل مرة يُعرض فيها) لمعظم البنود، ويومي "
        "للقطات ومع أي لقطة تؤخذ يدوياً، ومع كل تشغيل ليلي لتشغيلات المطابقة وقراءات البلوكشين.",
    ),
    "dictionary.category": (
        "The field's data category, which decides which roles see its values in full: general (every role), "
        "numbers, personal data, identity documents or bank data; blank for a data source, numbers for every KPI.",
        "فئة بيانات الحقل، وهي التي تحدد الأدوار التي ترى قيمه كاملة: عام (لكل الأدوار)، أو أرقام، أو بيانات "
        "شخصية، أو مستندات تعريفية، أو بيانات بنكية؛ وتكون فارغة لمصدر البيانات، وأرقاماً لكل المؤشرات.",
    ),
    "dictionary.owner_team": (
        "The staff team that answers for the entry, shown by its role's name: proposed by the system and changed by "
        "staff, never overwritten by a refresh once set; an entry cannot be approved without one.",
        "فريق الموظفين المسؤول عن البند، ويظهر باسم الدور: يقترحه النظام ويغيّره الموظفون، ولا يغيّره التحديث بعد "
        "تحديده؛ ولا يمكن اعتماد بند بلا فريق مسؤول.",
    ),
    "dictionary.approved": (
        "Yes once a staff member with approval rights approved the entry; back to No when staff edit its definition "
        "or team, an approver withdraws it, or the system changes its definition, source or calculation.",
        "نعم بعد أن يعتمد البند موظف يملك صلاحية الاعتماد؛ ويعود إلى لا عندما يعدّل الموظفون تعريفه أو فريقه، أو "
        "يسحب أحد المعتمدين الاعتماد، أو يغيّر النظام تعريفه أو مصدره أو طريقة حسابه.",
    ),
    "dictionary.approved_by": (
        "The e-mail of the staff member who approved the entry; blank until it is approved, and cleared when the "
        "approval is withdrawn.",
        "البريد الإلكتروني للموظف الذي اعتمد البند؛ ويكون فارغاً حتى يُعتمد، ويُمسح عند سحب الاعتماد.",
    ),
    "dictionary.approved_at": (
        "When the entry was approved (UTC); blank until it is approved, and cleared when the approval is withdrawn.",
        "وقت اعتماد البند (بتوقيت UTC)؛ ويكون فارغاً حتى يُعتمد، ويُمسح عند سحب الاعتماد.",
    ),
    "dictionary.updated_at": (
        "When the entry last changed (UTC): a refresh from the system that changed it, an edit by staff, or its "
        "approval or the withdrawal of that approval.",
        "وقت آخر تغيير في البند (بتوقيت UTC): تحديث من النظام غيّر فيه شيئاً، أو تعديل من الموظفين، أو اعتماده أو "
        "سحب ذلك الاعتماد.",
    ),
    # ------------------------------------------------------------------ approved reports
    "approved_reports.ref": _ref("ARP", "approved report", "للتقرير المعتمد"),
    "approved_reports.approved_at": (
        "When the report was approved and frozen (UTC).",
        "وقت اعتماد التقرير وتجميده (بتوقيت UTC).",
    ),
    "approved_reports.title": (
        "The approved report's title: the one given by the approver, else the template's name, else the library "
        "report's or dashboard's name, in the language it was approved in.",
        "عنوان التقرير المعتمد: العنوان الذي حدده المعتمد، وإلا اسم القالب، وإلا اسم تقرير المكتبة أو لوحة "
        "المؤشرات، باللغة التي اعتُمد بها.",
    ),
    "approved_reports.code": (
        "The library report's code (R-…) when the approved report comes from the reports library, also through a "
        "saved template built on one; blank for builder templates and dashboards.",
        "رمز تقرير المكتبة (R-…) عندما يكون التقرير المعتمد من مكتبة التقارير، ولو عبر قالب محفوظ مبني عليه؛ "
        "ويكون فارغاً لقوالب منشئ التقارير ولوحات المؤشرات.",
    ),
    "approved_reports.period": (
        "The period the figures cover, written in the language the report was approved in (the month to date when "
        "no period was chosen).",
        "الفترة التي تغطيها الأرقام مكتوبة باللغة التي اعتُمد بها التقرير (من أول الشهر حتى اليوم إذا لم تُحدَّد "
        "فترة).",
    ),
    "approved_reports.as_of": (
        "The moment the figures were computed, at approval (UTC); later changes to the records never alter them.",
        "لحظة حساب الأرقام عند الاعتماد (بتوقيت UTC)؛ ولا تغيّرها أي تعديلات لاحقة على السجلات.",
    ),
    "approved_reports.by": (
        "The e-mail of the staff member who approved the report.",
        "البريد الإلكتروني للموظف الذي اعتمد التقرير.",
    ),
    "approved_reports.corrections": (
        "How many corrections have been recorded against the report since it was approved; zero when none.",
        "عدد التصحيحات المسجلة على التقرير منذ اعتماده؛ ويكون صفراً إذا لم توجد.",
        "The number of corrections recorded for this approved report.",
        "عدد التصحيحات المسجلة لهذا التقرير المعتمد.",
    ),
    "approved_reports.hash": (
        "The SHA-256 fingerprint of the approved figures (each figure's code and value), which proves they have not "
        "changed since approval.",
        "بصمة SHA-256 للأرقام المعتمدة (رمز كل رقم وقيمته)، وهي تثبت أن الأرقام لم تتغير منذ اعتمادها.",
    ),
    # ------------------------------------------------------------------ corrections after approval
    "report_corrections.ref": (
        "The correction's permanent reference (COR-…), the same on every screen, in files and in search; it opens "
        "the approved report it corrects.",
        "المرجع الدائم للتصحيح (COR-…)، وهو نفسه في كل الشاشات والملفات والبحث، ويُفتح منه التقرير المعتمد الذي "
        "يصححه.",
        "Built from the record's own identifier: COR- followed by the first 12 characters of its internal ID, so it "
        "never changes.",
        "يُبنى من المعرّف الداخلي للسجل: البادئة COR- يليها أول 12 حرفاً من ذلك المعرّف، لذلك لا يتغير أبداً.",
    ),
    "report_corrections.recorded_at": (
        "When the correction was recorded (UTC).",
        "وقت تسجيل التصحيح (بتوقيت UTC).",
    ),
    "report_corrections.report": (
        "The title of the approved report the correction applies to; it opens that report.",
        "عنوان التقرير المعتمد الذي ينطبق عليه التصحيح، ويُفتح منه ذلك التقرير.",
    ),
    "report_corrections.figure": (
        "Which figure of the approved report is corrected, by its key in that report: a section's record count, "
        "number of groups or total, a KPI's code, or a dashboard's KPI or chart value; a position at approval cannot "
        "be corrected.",
        "الرقم الذي جرى تصحيحه في التقرير المعتمد بمفتاحه في ذلك التقرير: عدد سجلات قسم أو عدد مجموعاته أو أحد "
        "إجمالياته، أو رمز مؤشر، أو مؤشر أو قيمة رسم بياني في لوحة مؤشرات؛ ولا يُصحَّح رقم يمثّل الوضع عند الاعتماد.",
    ),
    "report_corrections.approved": (
        "The figure's value as it was approved, copied from the frozen report.",
        "قيمة الرقم كما اعتُمدت، منسوخة من التقرير المجمّد.",
    ),
    "report_corrections.now": (
        "The corrected value, as entered by the staff member who recorded the correction.",
        "القيمة المصححة كما أدخلها الموظف الذي سجّل التصحيح.",
    ),
    "report_corrections.explanation": (
        "Why the figure changed, as written by the staff member who recorded the correction (at least 10 "
        "characters).",
        "سبب تغيّر الرقم كما كتبه الموظف الذي سجّل التصحيح (10 أحرف على الأقل).",
    ),
    "report_corrections.audit_ref": (
        "The reference (AUD-…) of the audit trail entry that records the correction; blank if that entry could not "
        "be written.",
        "مرجع قيد سجل التدقيق الذي يوثّق التصحيح (AUD-…)؛ ويكون فارغاً إذا تعذّرت كتابة ذلك القيد.",
    ),
    "report_corrections.by": (
        "The e-mail of the staff member who recorded the correction (a role with approval or full edit rights).",
        "البريد الإلكتروني للموظف الذي سجّل التصحيح (دور يملك صلاحية الاعتماد أو صلاحية التعديل الكاملة).",
    ),
    # ------------------------------------------------------------------ exchange rates
    "fx_rates.date": (
        "The date the rate applies to; a payment in that currency is converted with the latest rate on or before "
        "its own date.",
        "التاريخ الذي ينطبق عليه السعر؛ وتُحوَّل الدفعة بتلك العملة بآخر سعر في تاريخها أو قبله.",
    ),
    "fx_rates.currency": (
        "The currency the rate is for, by its code (three to twelve letters or digits); never US dollars, the "
        "reporting currency.",
        "العملة التي يخصها السعر برمزها (من ثلاثة إلى اثني عشر حرفاً أو رقماً)؛ ولا تكون الدولار الأمريكي لأنه "
        "عملة التقارير.",
    ),
    "fx_rates.rate": (
        "How many US dollars one unit of the currency was worth on that date (always above zero).",
        "قيمة الوحدة الواحدة من العملة بالدولار الأمريكي في ذلك التاريخ (أكبر من صفر دائماً).",
    ),
    "fx_rates.source": (
        "Where the rate came from, as entered by the staff member; a fixed English note that staff entered it when "
        "no source was given.",
        "مصدر السعر كما أدخله الموظف؛ وتظهر عبارة ثابتة بالإنجليزية تفيد أن الموظفين أدخلوه إذا لم يُذكر مصدر.",
    ),
    "fx_rates.recorded": (
        "When the rate was first entered (UTC); entering a new rate for the same currency and date replaces the "
        "rate but keeps this time.",
        "وقت إدخال السعر أول مرة (بتوقيت UTC)؛ وإدخال سعر جديد للعملة والتاريخ نفسيهما يستبدل السعر ويُبقي هذا "
        "الوقت.",
    ),
    # ------------------------------------------------------------------ funding & acquisition packs
    "funding_packs.ref": _ref("PCK", "funding pack", "لحزمة التمويل"),
    "funding_packs.prepared_at": (
        "When the pack was first prepared (UTC); rebuilding a draft does not change it.",
        "وقت إعداد الحزمة أول مرة (بتوقيت UTC)؛ ولا يغيّره إعادة إعداد المسودة.",
    ),
    "funding_packs.title": (
        "The pack's title, given by the staff member who prepared it; it can be changed while the pack is a draft.",
        "عنوان الحزمة كما حدده الموظف الذي أعدّها، ويمكن تغييره ما دامت الحزمة مسودة.",
    ),
    "funding_packs.from": (
        "The first day of the period the pack's figures cover (included).",
        "أول يوم في الفترة التي تغطيها أرقام الحزمة (ويدخل ضمنها).",
    ),
    "funding_packs.to": (
        "The last day of the period the pack's figures cover (included).",
        "آخر يوم في الفترة التي تغطيها أرقام الحزمة (ويدخل ضمنها).",
    ),
    "funding_packs.status": (
        "Draft (it can still be renamed or rebuilt) or approved (frozen: its figures and files never change, and a "
        "new pack is prepared instead).",
        "مسودة (يمكن تغيير عنوانها أو إعادة إعدادها)، أو معتمد (مجمّدة: لا تتغير أرقامها وملفاتها، ويُعدّ بدلاً "
        "منها حزمة جديدة).",
    ),
    "funding_packs.by": (
        "The e-mail of the staff member who prepared the pack (a role with full access to the figures).",
        "البريد الإلكتروني للموظف الذي أعدّ الحزمة (دور يملك صلاحية كاملة على الأرقام).",
    ),
    "funding_packs.approved_by": (
        "The e-mail of the staff member with approval rights who approved the pack; blank while it is a draft.",
        "البريد الإلكتروني للموظف صاحب صلاحية الاعتماد الذي اعتمد الحزمة؛ ويكون فارغاً ما دامت مسودة.",
    ),
    "funding_packs.approved_at": (
        "When the pack was approved (UTC); blank while it is a draft.",
        "وقت اعتماد الحزمة (بتوقيت UTC)؛ ويكون فارغاً ما دامت مسودة.",
    ),
}
