"""The meaning of the registers' lists and columns (datasets/registers.py)."""
from __future__ import annotations

from .refs import _uuid

DATASETS = {
    "providers": ("Every company the platform pays for a service — payment gateways, identity checks, banks, hosting, "
                  "software and AI — with its category, contact and the fees recorded for it.",
                  "كل جهة تدفع لها المنصة مقابل خدمة — بوابات الدفع والتحقق من الهوية والبنوك والاستضافة والبرامج والذكاء "
                  "الاصطناعي — بتصنيفها وجهة التواصل والرسوم المسجلة لها."),
    "provider_services": ("Each service bought from a provider, how it is charged, the account it runs on, the platform "
                          "and legal entity that bear it, and the agreed price in force.",
                          "كل خدمة مشتراة من مزود، وأساس احتسابها والحساب الذي تعمل عليه والمنصة والكيان القانوني الذي "
                          "يتحملها والسعر المتفق عليه الساري."),
    "provider_fees": ("One row per fee, invoice line or subscription charge from a provider — and every refund, "
                      "settlement or reversal of one — with its amounts, dates, payment state and the operation it "
                      "belongs to. A fee booked as an expense is counted once, through the expense.",
                      "صف لكل رسم أو بند فاتورة أو رسم اشتراك من مزود — ولكل استرداد أو تسوية أو عكس له — بمبالغه "
                      "وتواريخه وحالة سداده والعملية المرتبط بها. الرسم المسجل كمصروف يُحتسب مرة واحدة من خلال المصروف."),
    "tech_assets": ("The central register of what the platform runs on: domains, servers, hosting, databases, storage, "
                    "backups, e-mail, software, development and maintenance, AI services, certificates and licences — "
                    "with owner, dates, cost, renewal and backup details. Secrets are never kept here.",
                    "السجل المركزي لما تعمل عليه المنصة: النطاقات والخوادم والاستضافة وقواعد البيانات والتخزين والنسخ "
                    "الاحتياطي والبريد والبرامج والتطوير والصيانة وخدمات الذكاء الاصطناعي والشهادات والتراخيص — بالمسؤول "
                    "والتواريخ والتكلفة والتجديد وبيانات النسخ الاحتياطي. لا تُحفظ هنا أي بيانات سرية."),
    "asset_events": ("The history of each technical asset: renewals completed, changes, actions, suspensions, "
                     "cancellations and backup restore tests, with the person responsible.",
                     "سجل كل أصل تقني: التجديدات المنجزة والتغييرات والإجراءات والإيقاف والإلغاء واختبارات استعادة "
                     "النسخ الاحتياطية، مع المسؤول عن كل منها."),
    "expenses": ("Every expense of the platforms and the company, from draft to full payment, with its category, "
                 "beneficiary, platform, entity, amounts, dates, status and documents.",
                 "كل مصروفات المنصات والشركة من المسودة حتى السداد الكامل، بتصنيفها والجهة المستفيدة والمنصة والكيان "
                 "والمبالغ والتواريخ والحالة والمستندات."),
    "expense_shares": ("The part of each expense borne by each platform and legal entity: a shared expense appears "
                       "once per part, an unshared one once at 100 %. Reports by platform or entity read this list.",
                       "الجزء الذي تتحمله كل منصة وكل كيان قانوني من كل مصروف: يظهر المصروف المشترك مرة لكل جزء، وغير "
                       "المشترك مرة واحدة بنسبة 100٪. التقارير حسب المنصة أو الكيان تُقرأ من هذه القائمة."),
    "expense_payments": ("Every payment made against an expense — several make a partial, then a full, payment — "
                         "with the date, method, account used and transfer reference.",
                         "كل دفعة سُددت عن مصروف — عدة دفعات تصنع السداد الجزئي ثم الكامل — بتاريخها ووسيلتها والحساب "
                         "المستخدم ومرجع التحويل."),
    "recurring_expenses": ("Schedules that create the same expense as a draft every month, quarter or year (rent, "
                           "salaries, subscriptions), and how many they have created.",
                           "جداول تنشئ المصروف نفسه كمسودة كل شهر أو ربع سنة أو سنة (الإيجار والرواتب والاشتراكات) "
                           "وعدد ما أنشأته منها."),
    "rights": ("What right the company holds over each platform, code, smart contract, domain, account or other "
               "digital asset, who holds it, under which document, its scope and term, and whether its file of "
               "documents is complete.",
               "الحق الذي تملكه الشركة على كل منصة وكود وعقد ذكي ونطاق وحساب وغيرها من الأصول الرقمية، وصاحبه، "
               "والمستند الذي يثبته، ونطاقه ومدته، ومدى اكتمال ملف مستنداته."),
    "register_documents": ("Every file kept with a register record — invoices, receipts, contracts, proofs of payment, "
                           "licences, handover records and more — with its version, review status and who uploaded it.",
                           "كل ملف محفوظ مع سجل من السجلات — الفواتير والإيصالات والعقود وإثباتات السداد والتراخيص ومحاضر "
                           "التسليم وغيرها — بإصداره وحالة مراجعته ومن رفعه."),
    "register_alerts": ("Alerts raised before a renewal, a service end, a right or document expiry or an expense due "
                        "date (at the configured reminders, e.g. 30, 15 and 7 days), and for incomplete rights files.",
                        "التنبيهات قبل التجديد أو انتهاء الخدمة أو انتهاء الحق أو المستند أو استحقاق المصروف (في مواعيد "
                        "التذكير المضبوطة مثل 30 و15 و7 أيام)، ولملفات الحقوق غير المكتملة."),
}

# The same meaning wherever the column appears.
COMMON = {
    "platform": ("The platform that bears the cost or benefits from the record (BRX, PropShare or shared).",
                 "المنصة التي تتحمل التكلفة أو تستفيد من السجل (BRX أو PropShare أو مشتركة)."),
    "entity": ("The legal entity that bears the cost or holds the record.", "الكيان القانوني الذي يتحمل التكلفة أو يملك السجل."),
    "category": ("The category from the editable list of this register.", "التصنيف من القائمة القابلة للتعديل لهذا السجل."),
    "currency": ("The original currency of the amounts on the row.", "العملة الأصلية لمبالغ هذا الصف."),
    "fx_rate": ("USD for one unit of the original currency, used to convert this record.",
                "عدد الدولارات لوحدة واحدة من العملة الأصلية، المستخدم لتحويل هذا السجل."),
    "fx_date": ("The date of the exchange rate used for the USD figure.", "تاريخ سعر الصرف المستخدم لرقم الدولار."),
    "description": ("What the cost or payment was for, in the words of whoever entered it.",
                    "الغرض من التكلفة أو الدفعة كما كتبه من أدخلها."),
    "provider": ("The service provider the record belongs to.", "مزود الخدمة الذي ينتمي إليه السجل."),
    "status": ("Where the record stands in its workflow.", "موقع السجل في مسار عمله."),
    "documents": ("Current documents kept with the record (its own and those linked to it).",
                  "المستندات الحالية المحفوظة مع السجل (الخاصة به والمرتبطة به)."),
    "date": ("The date the record is dated by in period filters and reports.",
             "التاريخ الذي يُعتمد للسجل في فلاتر الفترات والتقارير."),
    "active": ("Whether the record is still in use; inactive ones are kept for history.",
               "هل السجل ما زال مستخدماً؛ غير الفعال يُحتفظ به للتاريخ."),
    "payee": ("The provider paid, or the named beneficiary when it is not a provider.",
              "المزود المدفوع له، أو الجهة المستفيدة المسماة عندما لا تكون مزوداً."),
    "expense": ("The expense number (EXP-…) of the related expense — the unified reference that links it.",
                "رقم المصروف (EXP-…) المرتبط — المرجع الموحد الذي يربط بينهما."),
    "amount_usd": ("The amount converted to USD at the expense's stored rate.", "المبلغ محولاً إلى الدولار بسعر الصرف المحفوظ للمصروف."),
    "method": ("How the payment was made.", "طريقة تنفيذ الدفعة."),
    "note": ("Free-text note written with the record.", "ملاحظة نصية مكتوبة مع السجل."),
}

SPECIFIC = {
    "providers.name": ("The provider's name as used in the register.", "اسم المزود كما يُستخدم في السجل."),
    "providers.services": ("How many services of this provider are recorded.", "عدد خدمات هذا المزود المسجلة."),
    "providers.fees": ("How many fees, refunds and reversals are recorded for this provider.",
                       "عدد الرسوم والاستردادات والعكوس المسجلة لهذا المزود."),
    "providers.fees_usd": ("Total of this provider's fees in USD (refunds and reversals subtract), test records excluded.",
                           "إجمالي رسوم هذا المزود بالدولار (الاستردادات والعكوس تُطرح)، باستثناء السجلات التجريبية.",
                           "Sum of the USD total of its fees that are not cancelled.",
                           "مجموع إجمالي الرسوم بالدولار غير الملغاة."),
    "providers.account": ("The platform's account or customer number at the provider.", "رقم حساب المنصة أو رقم العميل لدى المزود."),
    "providers.contact": ("The person to contact at the provider.", "الشخص المسؤول عن التواصل لدى المزود."),
    "providers.contact_email": ("The e-mail of the contact at the provider.", "البريد الإلكتروني لجهة التواصل لدى المزود."),
    "providers.website": ("The provider's website or account portal.", "موقع المزود أو بوابة الحساب لديه."),
    "providers.integration": ("Whether fees are read from this provider automatically (Stripe) — the others are "
                              "imported from a file or entered.",
                              "هل تُقرأ الرسوم من هذا المزود آلياً (Stripe) — والباقي يُستورد من ملف أو يُدخل يدوياً."),
    "provider_services.provider": ("The provider that sells the service.", "المزود الذي يقدم الخدمة."),
    "provider_services.name": ("The service as named in the register (card processing, identity checks…).",
                               "الخدمة كما سُميت في السجل (معالجة البطاقات، التحقق من الهوية…)."),
    "provider_services.basis": ("How the service is charged: per transaction, per verification, by usage, monthly, "
                                "annually or once.", "أساس احتساب الخدمة: لكل معاملة أو تحقق أو حسب الاستخدام أو شهرياً أو سنوياً أو مرة واحدة."),
    "provider_services.price": ("The agreed price in force today (a percentage plus a fixed amount when both apply).",
                                "السعر المتفق عليه الساري اليوم (نسبة مئوية زائد مبلغ ثابت عند انطباقهما)."),
    "provider_services.price_from": ("The date the latest agreed price takes effect.", "تاريخ سريان آخر سعر متفق عليه."),
    "provider_services.account": ("The account the service runs on.", "الحساب الذي تعمل عليه الخدمة."),
    "provider_fees.provider": ("The provider that charged the fee.", "المزود الذي فرض الرسم."),
    "provider_fees.service": ("The service the fee is for.", "الخدمة التي يخصها الرسم."),
    "provider_fees.kind": ("Charge, refund, settlement or a reversed fee; refunds and reversals are negative.",
                           "رسم أو استرداد أو تسوية أو رسم معكوس؛ الاسترداد والعكس بالسالب."),
    "provider_fees.basis": ("How this fee was charged.", "أساس احتساب هذا الرسم."),
    "provider_fees.amount": ("The fee before tax in its original currency.", "الرسم قبل الضريبة بعملته الأصلية."),
    "provider_fees.tax": ("Tax on the fee, when it applies.", "الضريبة على الرسم عند انطباقها."),
    "provider_fees.total": ("Fee plus tax in the original currency.", "الرسم مع الضريبة بالعملة الأصلية.",
                            "Amount + tax.", "المبلغ + الضريبة."),
    "provider_fees.total_usd": ("The total in USD at the rate of the date the fee arose; blank when no rate is on record.",
                                "الإجمالي بالدولار بسعر تاريخ نشوء الرسم؛ فارغ إن لم يوجد سعر مسجل.",
                                "Total × the USD rate on or before the fee date.", "الإجمالي × سعر الدولار في تاريخ الرسم أو قبله."),
    "provider_fees.gross": ("For a fee taken out of a payment: what the payer paid.", "للرسم المخصوم من دفعة: ما دفعه الدافع."),
    "provider_fees.net": ("For a fee taken out of a payment: what arrived after the fee.", "للرسم المخصوم من دفعة: ما وصل بعد خصم الرسم.",
                          "Gross amount − fee total.", "المبلغ الإجمالي − إجمالي الرسم."),
    "provider_fees.borne_by": ("Who bears the fee: the platform, the investor, a partner, or shared.",
                               "من يتحمل الرسم: المنصة أو المستثمر أو شريك أو بالمشاركة."),
    "provider_fees.invoice_no": ("The provider's invoice number.", "رقم فاتورة المزود."),
    "provider_fees.invoice_date": ("The date on the provider's invoice.", "تاريخ فاتورة المزود."),
    "provider_fees.due_date": ("When the fee must be paid.", "تاريخ استحقاق سداد الرسم."),
    "provider_fees.paid_date": ("When the fee was paid (separate from its due date).", "تاريخ سداد الرسم (منفصل عن تاريخ الاستحقاق)."),
    "provider_fees.payment_status": ("Unpaid, partly paid, paid, deducted at source, refunded or cancelled.",
                                     "غير مدفوع أو مدفوع جزئياً أو مدفوع أو مخصوم من المصدر أو مسترد أو ملغى."),
    "provider_fees.payment_ref": ("The reference of the transfer that paid the fee.", "مرجع التحويل الذي سُدد به الرسم."),
    "provider_fees.transaction": ("The reference of the operation the fee belongs to (a payment, purchase or deposit).",
                                  "مرجع العملية التي يخصها الرسم (دفعة أو شراء أو إيداع)."),
    "provider_fees.investor": ("The investor of the operation the fee belongs to.", "المستثمر صاحب العملية التي يخصها الرسم."),
    "provider_fees.property": ("The property of the operation the fee belongs to.", "العقار الخاص بالعملية التي يخصها الرسم."),
    "provider_fees.origin": ("Whether the fee was imported automatically, from a file, or entered by hand.",
                             "هل استُورد الرسم آلياً أو من ملف أو أُدخل يدوياً."),
    "provider_fees.source_ref": ("The provider's own id for the fee — recorded once, so it is never counted twice.",
                                 "معرّف الرسم لدى المزود — يُسجل مرة واحدة فلا يُحتسب مرتين."),
    "tech_assets.name": ("The asset or service as named in the register.", "الأصل أو الخدمة كما سُمي في السجل."),
    "tech_assets.platforms": ("The platforms that depend on the asset.", "المنصات التي تعتمد على الأصل."),
    "tech_assets.criticality": ("How important the asset is to keeping the platform running.", "مدى أهمية الأصل لاستمرار تشغيل المنصة."),
    "tech_assets.next": ("The next date to watch: the renewal date, else the end date.", "التاريخ القادم للمتابعة: تاريخ التجديد وإلا تاريخ الانتهاء.",
                         "Renewal date, or the end date when there is no renewal date.", "تاريخ التجديد، أو تاريخ الانتهاء عند غيابه."),
    "tech_assets.renewal_state": ("Overdue, due soon (inside its reminder window), not due yet, without a date, or closed.",
                                  "متأخر، أو يستحق قريباً (داخل نافذة التذكير)، أو لم يحن موعده، أو بلا تاريخ، أو مغلق.",
                                  "Compares the next date with today and the asset's largest reminder (else the default).",
                                  "يقارن التاريخ القادم باليوم وبأكبر موعد تذكير للأصل (وإلا الافتراضي)."),
    "tech_assets.owner_entity": ("The company that holds the account or subscription.", "الشركة صاحبة الحساب أو الاشتراك."),
    "tech_assets.internal_owner": ("The staff member responsible for the asset.", "الموظف المسؤول عن الأصل."),
    "tech_assets.follow_up": ("The staff member who receives its renewal alerts.", "الموظف الذي يتلقى تنبيهات تجديده."),
    "tech_assets.subscription_no": ("The subscription or contract number with the provider.", "رقم الاشتراك أو العقد لدى المزود."),
    "tech_assets.start": ("When the service started.", "تاريخ بدء الخدمة."),
    "tech_assets.end": ("When the service ends or expires.", "تاريخ انتهاء الخدمة."),
    "tech_assets.renewal": ("When the next renewal or payment falls due.", "تاريخ استحقاق التجديد أو الدفعة القادمة."),
    "tech_assets.cycle": ("How often the asset is paid for.", "دورية سداد تكلفة الأصل."),
    "tech_assets.cost": ("The cost of one billing cycle in its original currency.", "تكلفة دورة سداد واحدة بعملتها الأصلية."),
    "tech_assets.cost_usd": ("The cost of one billing cycle in USD.", "تكلفة دورة سداد واحدة بالدولار."),
    "tech_assets.monthly_usd": ("The cost spread per month in USD — the technical commitment; one-time, usage-based and "
                                "cancelled assets are not commitments.",
                                "التكلفة موزعة شهرياً بالدولار — الالتزام التقني؛ التكاليف لمرة واحدة أو حسب الاستخدام والأصول "
                                "الملغاة ليست التزامات.",
                                "Monthly = cost; quarterly ÷ 3; annual ÷ 12; several years ÷ the months of the term (24 when "
                                "the term is not recorded).",
                                "الشهري = التكلفة؛ الربع سنوي ÷ 3؛ السنوي ÷ 12؛ متعدد السنوات ÷ أشهر المدة (24 إن لم تُسجل المدة)."),
    "tech_assets.auto_renew": ("Whether the provider renews it automatically.", "هل يجدده المزود تلقائياً."),
    "tech_assets.cancel": ("Marked to be cancelled before its next renewal.", "مُعلَّم للإلغاء قبل تجديده القادم."),
    "tech_assets.backup_location": ("Where its backups are stored.", "مكان حفظ نسخه الاحتياطية."),
    "tech_assets.backup_frequency": ("How often it is backed up.", "وتيرة أخذ النسخ الاحتياطية."),
    "tech_assets.restore_test": ("The date of the last test that restored a backup.", "تاريخ آخر اختبار لاستعادة نسخة احتياطية."),
    "tech_assets.restore_result": ("What the last restore test showed.", "نتيجة آخر اختبار استعادة."),
    "asset_events.asset": ("The asset the event happened to.", "الأصل الذي وقع عليه الحدث."),
    "asset_events.kind": ("What happened: renewal, change, action, suspension, cancellation, reactivation or restore test.",
                          "ما حدث: تجديد أو تعديل أو إجراء أو إيقاف أو إلغاء أو إعادة تفعيل أو اختبار استعادة."),
    "asset_events.new_renewal": ("The renewal date set by a completed renewal.", "تاريخ التجديد الذي حدده التجديد المنجز."),
    "asset_events.new_end": ("The end date set by a completed renewal.", "تاريخ الانتهاء الذي حدده التجديد المنجز."),
    "asset_events.amount": ("What the renewal cost, in its currency.", "تكلفة التجديد بعملتها."),
    "asset_events.restore": ("The result of a backup restore test.", "نتيجة اختبار استعادة النسخة الاحتياطية."),
    "asset_events.responsible": ("The staff member responsible for what was done.", "الموظف المسؤول عما تم."),
    "expenses.requested_by": ("The staff member who asked for the expense.", "الموظف الذي طلب المصروف."),
    "expenses.department": ("The department that bears the expense.", "القسم الذي يتحمل المصروف."),
    "expenses.property": ("The property the expense is for, when it relates to one.", "العقار الذي يخصه المصروف عند ارتباطه بعقار."),
    "expenses.project": ("The project the expense is for, when it relates to one.", "المشروع الذي يخصه المصروف عند ارتباطه بمشروع."),
    "expenses.amount": ("The expense before tax in its original currency.", "المصروف قبل الضريبة بعملته الأصلية."),
    "expenses.tax": ("Tax on the expense, when it applies.", "الضريبة على المصروف عند انطباقها."),
    "expenses.total": ("Amount plus tax in the original currency.", "المبلغ مع الضريبة بالعملة الأصلية.",
                       "Amount + tax.", "المبلغ + الضريبة."),
    "expenses.paid": ("What has been paid so far, in the original currency.", "ما سُدد حتى الآن بالعملة الأصلية.",
                      "Sum of the expense's payments.", "مجموع دفعات المصروف."),
    "expenses.remaining": ("What is still to be paid, in the original currency.", "المتبقي للسداد بالعملة الأصلية.",
                           "Total − paid.", "الإجمالي − المدفوع."),
    "expenses.total_usd": ("The total in USD at the rate of the expense date; blank when no rate is on record.",
                           "الإجمالي بالدولار بسعر تاريخ المصروف؛ فارغ إن لم يوجد سعر مسجل.",
                           "Total × the USD rate on or before the expense date.", "الإجمالي × سعر الدولار في تاريخ المصروف أو قبله."),
    "expenses.paid_usd": ("What has been paid, in USD at the expense's stored rate.", "المدفوع بالدولار بسعر الصرف المحفوظ للمصروف.",
                          "Paid × the expense's USD rate.", "المدفوع × سعر الدولار للمصروف."),
    "expenses.remaining_usd": ("What remains to be paid, in USD at the expense's stored rate.", "المتبقي بالدولار بسعر الصرف المحفوظ للمصروف.",
                               "(Total − paid) × the expense's USD rate.", "(الإجمالي − المدفوع) × سعر الدولار للمصروف."),
    "expenses.due_date": ("When the expense must be paid (separate from the date it was paid).",
                          "تاريخ استحقاق المصروف (منفصل عن تاريخ سداده)."),
    "expenses.paid_date": ("The date of the payment that completed it.", "تاريخ الدفعة التي أكملت سداده."),
    "expenses.method": ("How the expense was paid.", "طريقة سداد المصروف."),
    "expenses.source": ("Entered by hand, booked from a provider fee or an asset renewal, or created by a recurring schedule.",
                        "أُدخل يدوياً أو سُجل من رسم مزود أو تجديد أصل أو أنشأه جدول متكرر."),
    "expenses.shared": ("Split across more than one platform or legal entity.", "موزع على أكثر من منصة أو كيان قانوني."),
    "expenses.approved_by": ("The staff member who approved the expense.", "الموظف الذي اعتمد المصروف."),
    "expenses.approved_at": ("When the expense was approved.", "تاريخ اعتماد المصروف."),
    "expenses.reason": ("Why the expense was rejected or cancelled.", "سبب رفض المصروف أو إلغائه."),
    "expense_shares.percent": ("The share of the expense this platform or entity bears.", "حصة المصروف التي تتحملها هذه المنصة أو الكيان."),
    "expense_shares.amount": ("The part of the expense total borne here, in the original currency.",
                              "جزء إجمالي المصروف المحمل هنا بالعملة الأصلية.", "Expense total × share.", "إجمالي المصروف × الحصة."),
    "expense_shares.paid_usd": ("The paid part of this share, in USD.", "الجزء المدفوع من هذه الحصة بالدولار.",
                                "Paid × share × the expense's USD rate.", "المدفوع × الحصة × سعر الدولار للمصروف."),
    "expense_payments.date": ("The date the payment was made.", "تاريخ تنفيذ الدفعة."),
    "expense_payments.amount": ("The payment in the expense's currency.", "الدفعة بعملة المصروف."),
    "expense_payments.account": ("The platform bank account (or other account) the payment left from.",
                                 "الحساب البنكي للمنصة (أو غيره) الذي خرجت منه الدفعة."),
    "expense_payments.reference": ("The bank or transfer reference of the payment.", "المرجع البنكي أو مرجع تحويل الدفعة."),
    "expense_payments.by": ("The staff member who recorded the payment.", "الموظف الذي سجل الدفعة."),
    "recurring_expenses.amount": ("The amount of each expense the schedule creates.", "مبلغ كل مصروف ينشئه الجدول."),
    "recurring_expenses.frequency": ("How often the expense is created.", "دورية إنشاء المصروف."),
    "recurring_expenses.next_date": ("The date of the next expense the schedule will create.", "تاريخ المصروف التالي الذي سينشئه الجدول."),
    "recurring_expenses.end_date": ("The last date the schedule creates an expense for.", "آخر تاريخ ينشئ له الجدول مصروفاً."),
    "recurring_expenses.generated": ("How many expenses the schedule has created.", "عدد المصروفات التي أنشأها الجدول."),
    "rights.title": ("The rights record as named in the register.", "سجل الحق كما سُمي في السجل."),
    "rights.subject": ("What the right covers: a platform, code, smart contract, domain, account, design, trademark…",
                       "ما يغطيه الحق: منصة أو كود أو عقد ذكي أو نطاق أو حساب أو تصميم أو علامة تجارية…"),
    "rights.right_type": ("The exact right held: ownership, licence to use, subscription, account management or assignment.",
                          "الحق المملوك بدقة: ملكية أو ترخيص باستخدام أو اشتراك أو حق إدارة حساب أو تنازل."),
    "rights.asset": ("The technical asset the right is about.", "الأصل التقني الذي يخصه الحق."),
    "rights.platforms": ("The platforms the right concerns.", "المنصات التي يخصها الحق."),
    "rights.legal_holder": ("Who legally holds the right.", "صاحب الحق القانوني."),
    "rights.contracting_party": ("Who signed for the company.", "الجهة المتعاقدة عن الشركة."),
    "rights.manager": ("Who is authorised to manage the account or asset.", "المفوض بإدارة الحساب أو الأصل."),
    "rights.counterparty": ("The provider or other party on the other side of the document.", "المزود أو الطرف الآخر في المستند."),
    "rights.document_no": ("The number of the document that grants the right.", "رقم المستند الذي يمنح الحق."),
    "rights.document_date": ("The date of that document.", "تاريخ ذلك المستند."),
    "rights.version": ("The version of the document recorded.", "إصدار المستند المسجل."),
    "rights.expires_on": ("When the right ends, when it is limited in time.", "تاريخ انتهاء الحق عندما يكون محدد المدة."),
    "rights.renewal_on": ("When the right must be renewed.", "تاريخ وجوب تجديد الحق."),
    "rights.repository": ("The code repository the documents cover.", "مستودع الكود الذي تغطيه المستندات."),
    "rights.release": ("The release or version the handover covers.", "الإصدار أو النسخة التي يشملها التسليم."),
    "rights.custodian": ("Who keeps the copy (code, backups, originals).", "مسؤول حفظ النسخة (الكود والنسخ الاحتياطية والأصول)."),
    "rights.handover_ref": ("The reference of the handover / acceptance record.", "مرجع محضر التسليم والاستلام."),
    "rights.can_modify": ("Whether the contract grants the right to modify, as recorded.", "هل يمنح العقد حق التعديل كما سُجل."),
    "rights.can_operate": ("Whether the contract grants the right to operate, as recorded.", "هل يمنح العقد حق التشغيل كما سُجل."),
    "rights.can_transfer": ("Whether the contract grants the right to transfer, as recorded.", "هل يمنح العقد حق النقل كما سُجل."),
    "rights.completeness": ("Whether every required document is on file, approved and in force.",
                            "هل كل مستند مطلوب محفوظ ومعتمد وساري.",
                            "Complete when each required document type has a current approved document that has not "
                            "expired.", "مكتمل عندما يكون لكل نوع مستند مطلوب مستند حالي معتمد غير منتهي."),
    "rights.missing": ("The required documents that are missing, expired or still pending review.",
                       "المستندات المطلوبة الناقصة أو المنتهية أو التي ما زالت بانتظار المراجعة."),
    "rights.completion_owner": ("Who is responsible for completing the file.", "المسؤول عن استكمال الملف."),
    "rights.reviewer": ("The authorised reviewer who checked the right's content.", "المراجع المخول الذي تحقق من مضمون الحق."),
    "rights.reviewed_at": ("When the reviewer approved or returned the record.", "تاريخ اعتماد المراجع للسجل أو إعادته."),
    "register_documents.record_type": ("The kind of register record the document is kept with.", "نوع سجل السجلات المرفق به المستند."),
    "register_documents.record": ("The record the document is kept with.", "السجل المرفق به المستند."),
    "register_documents.doc_type": ("Invoice, receipt, contract, proof of payment, licence, handover record…",
                                    "فاتورة أو إيصال أو عقد أو إثبات سداد أو ترخيص أو محضر تسليم…"),
    "register_documents.title": ("The document's title.", "عنوان المستند."),
    "register_documents.number": ("The document's own number.", "رقم المستند نفسه."),
    "register_documents.doc_date": ("The date on the document.", "التاريخ المدون على المستند."),
    "register_documents.version": ("The version: a replacement is the next version; earlier ones are kept.",
                                   "الإصدار: البديل هو الإصدار التالي؛ والسابقة يُحتفظ بها."),
    "register_documents.current": ("Whether this is the version in force.", "هل هذا هو الإصدار الساري."),
    "register_documents.expires_on": ("When the document expires, when it does.", "تاريخ انتهاء المستند إن كان له تاريخ."),
    "register_documents.file_name": ("The name of the uploaded file.", "اسم الملف المرفوع."),
    "register_documents.size": ("The size of the file in bytes.", "حجم الملف بالبايت."),
    "register_documents.scan": ("What the upload check found: file type verified, antivirus clean, or blocked.",
                                "نتيجة فحص الرفع: التحقق من نوع الملف أو سلامته من الفيروسات أو حجبه."),
    "register_documents.uploaded_by": ("Who uploaded the file.", "من رفع الملف."),
    "register_documents.uploaded_at": ("When the file was uploaded.", "وقت رفع الملف."),
    "register_documents.approved_by": ("Who approved the document.", "من اعتمد المستند."),
    "register_documents.approved_at": ("When the document was approved.", "تاريخ اعتماد المستند."),
    "register_alerts.due_on": ("The date the alert is about (renewal, end, expiry or due date).", "التاريخ الذي يخصه التنبيه (تجديد أو انتهاء أو استحقاق)."),
    "register_alerts.kind": ("What the alert is about.", "موضوع التنبيه."),
    "register_alerts.record_type": ("The kind of record the alert is about.", "نوع السجل الذي يخصه التنبيه."),
    "register_alerts.record": ("The name of the record the alert is about.", "اسم السجل الذي يخصه التنبيه."),
    "register_alerts.days_before": ("The reminder reached: days before the date (30, 15, 7…); −1 means overdue.",
                                    "موعد التذكير الذي وصل إليه: أيام قبل التاريخ (30 و15 و7…)؛ و−1 تعني متأخراً."),
    "register_alerts.assignee": ("The staff member who follows the alert up.", "الموظف المسؤول عن متابعة التنبيه."),
    "register_alerts.emailed": ("When the alert was e-mailed to its follow-up person.", "وقت إرسال التنبيه بالبريد لمسؤول المتابعة."),
    "register_alerts.raised": ("When the alert was raised.", "وقت إطلاق التنبيه."),
    "register_alerts.resolved": ("When the alert was closed.", "وقت إغلاق التنبيه."),
}

REFS = {
    "providers": ("PRV", "provider", "لمزود الخدمة"),
    "provider_services": ("SVC", "provider service", "لخدمة المزود"),
    "provider_fees": ("FEE", "provider fee", "لرسم المزود"),
    "tech_assets": ("AST", "technical asset", "للأصل التقني"),
    "asset_events": ("AEV", "asset event", "لحدث الأصل"),
    "expense_payments": ("EXPY", "expense payment", "لدفعة المصروف"),
    "recurring_expenses": ("REC", "recurring expense", "للمصروف المتكرر"),
    "rights": ("RGT", "rights record", "لسجل الحق"),
    "register_documents": ("RDC", "register document", "لمستند السجل"),
    "register_alerts": ("ALR", "register alert", "لتنبيه السجل"),
}


FIELDS: dict = {}   # the registers' columns are looked up by `field` (no import of the datasets here)


def field(dataset_key: str, column_key: str):
    """The meaning of a registers column: its own entry, else the meaning it shares with the other lists."""
    if dataset_key not in DATASETS:
        return None
    if column_key == "ref":
        if dataset_key == "expenses":
            return ("The expense's number (EXP-year-sequence), the same on every screen, in files and in search.",
                    "رقم المصروف (EXP-السنة-التسلسل)، وهو نفسه في كل الشاشات والملفات والبحث.",
                    "Given when the expense is created: EXP-, the year of its date and the next number of that year.",
                    "يُعطى عند إنشاء المصروف: EXP- وسنة تاريخه والرقم التالي في تلك السنة.")
        return _uuid(*REFS[dataset_key]) if dataset_key in REFS else None
    return SPECIFIC.get(f"{dataset_key}.{column_key}") or COMMON.get(column_key)
