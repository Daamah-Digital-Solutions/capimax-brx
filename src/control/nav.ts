// The Control Center menu: 20 modules organised by daily work (G-03), each with its screens
// exactly as listed in the approved proposal (84 screens). `to` is the route of the screen.
import {
  BadgeCheck,
  BarChart3,
  Building2,
  Coins,
  Database,
  FileStack,
  Receipt,
  Scale,
  Server,
  Gauge,
  HandCoins,
  Handshake,
  Landmark,
  LifeBuoy,
  Link2,
  Repeat,
  Search,
  ShieldCheck,
  Wallet,
  Waves,
  type LucideIcon,
} from "lucide-react";
import type { Capability, Level, QueryParams } from "./types";

export interface Screen {
  code: string;
  en: string;
  ar: string;
  to: string;
}

export interface Module {
  code: string;
  /** The short menu label (the full proposal name stays on the page header). */
  short: [string, string];
  icon: LucideIcon;
  screens: Screen[];
}

const s = (code: string, en: string, ar: string, to?: string): Screen => ({ code, en, ar, to: to ?? `/control/s/${code}` });

export const MODULES: Module[] = [
  {
    code: "M01",
    short: ["Dashboards", "لوحات المؤشرات"],
    icon: Gauge,
    screens: [
      s("M01-S1", "Executive summary", "الملخص التنفيذي", "/control/dashboard/summary"),
      s("M01-S2", "Sales & collection", "المبيعات والتحصيل", "/control/dashboard/sales"),
      s("M01-S3", "Installments & arrears", "الأقساط والمتأخرات", "/control/dashboard/installments"),
      s("M01-S4", "Liquidity & trading", "السيولة والتداول", "/control/dashboard/liquidity"),
      s("M01-S5", "Platform revenue", "إيرادات المنصة", "/control/dashboard/revenue"),
      s("M01-S6", "Investor journey", "رحلة المستثمر", "/control/dashboard/journey"),
      s("M01-S7", "Geographic distribution", "التوزيع الجغرافي", "/control/dashboard/geography"),
      s("M01-S8", "Concentration indicators", "مؤشرات التركز", "/control/dashboard/concentration"),
      s("M01-S9", "Costs, commitments & operating result", "التكاليف والالتزامات والنتيجة التشغيلية", "/control/dashboard/costs"),
      s("KPI", "All KPIs & definitions", "كل المؤشرات وتعريفاتها", "/control/kpis"),
    ],
  },
  {
    code: "M02",
    short: ["Investors", "المستثمرون"],
    icon: Search,
    screens: [
      s("M02-S1", "Unified search", "البحث الموحّد", "/control/search"),
      s("M02-S2", "Investor profile", "ملف المستثمر"),
      s("M02-S3", "Investor statements", "كشوف المستثمر", "/control/reports/run/R-07"),
    ],
  },
  {
    code: "M03",
    short: ["KYC & documents", "التحقق والمستندات"],
    icon: BadgeCheck,
    screens: [
      s("M03-S1", "Verification register", "سجل التحقق"),
      s("M03-S2", "Document archive", "أرشيف المستندات"),
      s("M03-S3", "Document preview", "معاينة المستند"),
      s("M03-S4", "Missing & expired documents", "المستندات الناقصة والمنتهية"),
      s("M03-S5", "Archiving settings", "إعدادات الأرشفة", "/control/archive"),
    ],
  },
  {
    code: "M04",
    short: ["Properties", "العقارات"],
    icon: Building2,
    screens: [
      s("M04-S1", "Property register", "سجل العقارات"),
      s("M04-S2", "Property profile", "ملف العقار", "/control/pick/property"),
      s("M04-S3", "Buyers & holders statement", "كشف المشترين والحائزين", "/control/reports/run/R-12"),
      s("M04-S4", "Price & valuation history", "سجل الأسعار والتقييم"),
      s("M04-S5", "Rental returns", "العوائد الإيجارية", "/control/rent-periods"),
    ],
  },
  {
    code: "M05",
    short: ["Developers & owners", "المطورون والملاك"],
    icon: Handshake,
    screens: [
      s("M05-S1", "Developers register", "سجل المطورين"),
      s("M05-S2", "Developer profile", "ملف المطور", "/control/pick/developer"),
      s("M05-S3", "Project profile", "ملف المشروع", "/control/projects"),
      s("M05-S4", "Owners register", "سجل الملاك"),
      s("M05-S5", "Owner profile", "ملف المالك", "/control/pick/owner"),
      s("M05-S6", "Listing requests", "طلبات الإدراج"),
    ],
  },
  {
    code: "M06",
    short: ["Brokers & commissions", "الوسطاء والعمولات"],
    icon: HandCoins,
    screens: [
      s("M06-S1", "Brokers register", "سجل الوسطاء"),
      s("M06-S2", "Broker profile", "ملف الوسيط", "/control/pick/broker"),
      s("M06-S3", "Referrals statement", "كشف الإحالات"),
      s("M06-S4", "Commissions register", "سجل العمولات"),
      s("M06-S5", "Commission payouts", "صرف العمولات"),
    ],
  },
  {
    code: "M07",
    short: ["Secondary market", "السوق الثانوي"],
    icon: Repeat,
    screens: [
      s("M07-S1", "Secondary market dashboard", "لوحة السوق الثانوي", "/control/markets/secondary"),
      s("M07-S2", "Offers register", "سجل العروض"),
      s("M07-S3", "Deal profile", "ملف الصفقة", "/control/pick/secondary_deal"),
      s("M07-S4", "Trading analytics", "تحليلات التداول", "/control/markets/secondary/analytics"),
    ],
  },
  {
    code: "M08",
    short: ["Liquidity market", "سوق السيولة"],
    icon: Waves,
    screens: [
      s("M08-S1", "Liquidity market dashboard", "لوحة سوق السيولة", "/control/markets/liquidity"),
      s("M08-S2", "Providers register", "سجل المزودين"),
      s("M08-S3", "Provider profile", "ملف المزود", "/control/pick/lp"),
      s("M08-S4", "Provider account statement", "كشف حساب المزود", "/control/reports/run/R-25"),
      s("M08-S5", "Incoming, executed & pending requests", "الطلبات الواردة والمنفذة والمعلقة"),
    ],
  },
  {
    code: "M09",
    short: ["Finance & banks", "المالية والبنوك"],
    icon: Landmark,
    screens: [
      s("M09-S1", "Platform bank accounts", "حسابات المنصة البنكية", "/control/finance/accounts"),
      s("M09-S2", "Payments register", "سجل المدفوعات"),
      s("M09-S3", "Deposits", "الإيداعات"),
      s("M09-S4", "Pending withdrawal requests", "طلبات السحب المعلقة"),
      s("M09-S5", "Executed withdrawals", "السحوبات المنفذة"),
      s("M09-S6", "Bank reconciliation", "المطابقة البنكية", "/control/finance/bank"),
      s("M09-S7", "Payment gateway reconciliation", "مطابقة بوابات الدفع"),
      s("M09-S8", "Financial discrepancies", "الفروقات المالية", "/control/finance/reconciliation"),
      s("M09-S9", "Client money & revenue", "أموال العملاء والإيرادات", "/control/finance/money"),
      s("FX", "Exchange rates", "أسعار الصرف", "/control/finance/fx"),
    ],
  },
  {
    code: "M10",
    short: ["Wallets & ledger", "المحافظ والقيود"],
    icon: Wallet,
    screens: [
      s("M10-S1", "Wallets register", "سجل المحافظ"),
      s("M10-S2", "Wallet statement", "كشف المحفظة", "/control/pick/wallet"),
      s("M10-S3", "Entries register", "سجل القيود"),
      s("M10-S4", "Financial vs digital comparison", "مقارنة المالي بالرقمي", "/control/wallets/compare"),
    ],
  },
  {
    code: "M11",
    short: ["Blockchain", "البلوكشين"],
    icon: Link2,
    screens: [
      s("M11-S1", "Smart contracts register", "سجل العقود الذكية"),
      s("M11-S2", "Contract profile", "ملف العقد", "/control/pick/contract"),
      s("M11-S3", "Blockchain transactions", "معاملات البلوكشين"),
      s("M11-S4", "Holdings reconciliation", "مطابقة الحيازات"),
      s("M11-S5", "Certificates register", "سجل الشهادات"),
      s("M11-S6", "Certificates follow-up list", "قائمة متابعة الشهادات"),
    ],
  },
  {
    code: "M12",
    short: ["Operations", "العمليات"],
    icon: LifeBuoy,
    screens: [
      s("M12-S1", "Installments & collection", "الأقساط والتحصيل"),
      s("M12-S2", "Returns & distributions", "العوائد والتوزيعات"),
      s("M12-S3", "Transfers & gifts", "التحويلات والهدايا"),
      s("M12-S4", "Family, beneficiaries & claims", "العائلة والمستفيدون والمطالبات"),
      s("M12-S5", "Support requests", "طلبات الدعم"),
      s("M12-S6", "Exceptions list", "قائمة الاستثناءات", "/control/exceptions"),
    ],
  },
  {
    code: "M13",
    short: ["Reports", "التقارير"],
    icon: BarChart3,
    screens: [
      s("M13-S1", "Reports library", "مكتبة التقارير", "/control/reports"),
      s("M13-S2", "Custom report builder", "منشئ التقارير المخصصة", "/control/reports/builder"),
      s("M13-S3", "Saved templates", "القوالب المحفوظة", "/control/reports/templates"),
      s("M13-S4", "Scheduled reports", "التقارير المجدولة", "/control/reports/schedules"),
      s("M13-S5", "Downloads centre", "مركز التنزيلات", "/control/downloads"),
    ],
  },
  {
    code: "M14",
    short: ["Data & history", "البيانات والسجل التاريخي"],
    icon: Database,
    screens: [
      s("M14-S1", "Data dictionary", "دليل البيانات", "/control/dictionary"),
      s("M14-S2", "Data quality dashboard", "لوحة جودة البيانات", "/control/quality"),
      s("M14-S3", "Reports as of a reference date", "التقارير بتاريخ مرجعي", "/control/history/as-of"),
      s("M14-S4", "Approved reports archive", "أرشيف التقارير المعتمدة", "/control/history/approved"),
    ],
  },
  {
    code: "M15",
    short: ["Access & audit", "الصلاحيات والتدقيق"],
    icon: ShieldCheck,
    screens: [
      s("M15-S1", "Users & roles", "المستخدمون والأدوار", "/control/staff"),
      s("M15-S2", "Permissions matrix", "مصفوفة الصلاحيات", "/control/roles"),
      s("M15-S3", "Audit log", "سجل التدقيق"),
      s("M15-S4", "Sensitive documents access log", "سجل الوصول للمستندات الحساسة"),
      s("M15-S5", "Approvals queue", "قائمة الاعتمادات", "/control/approvals"),
    ],
  },
  {
    code: "M16",
    short: ["Funding pack", "حزمة التمويل"],
    icon: FileStack,
    screens: [
      s("M16-S1", "Pack builder", "منشئ الحزمة", "/control/packs/new"),
      s("M16-S2", "Detailed internal version", "النسخة الداخلية التفصيلية", "/control/packs?view=internal"),
      s("M16-S3", "Redacted external version", "النسخة الخارجية المحجوبة", "/control/packs?view=external"),
      s("M16-S4", "Approved packs register", "سجل الحزم المعتمدة", "/control/packs?status=approved"),
    ],
  },
  {
    code: "M17",
    short: ["Provider fees", "رسوم المزودين"],
    icon: Receipt,
    screens: [
      s("M17-S1", "Provider fees", "رسوم مزودي الخدمات", "/control/registers/fees"),
      s("M17-S2", "Providers, services & prices", "المزودون والخدمات والأسعار", "/control/registers/providers"),
      s("M17-S3", "Import fees", "استيراد الرسوم", "/control/registers/fees/import"),
    ],
  },
  {
    code: "M18",
    short: ["Technical assets", "الأصول التقنية"],
    icon: Server,
    screens: [
      s("M18-S1", "Technical assets & services", "الأصول والخدمات التقنية", "/control/registers/assets"),
      s("M18-S2", "Renewal & expiry alerts", "تنبيهات التجديد والانتهاء", "/control/registers/alerts"),
    ],
  },
  {
    code: "M19",
    short: ["Expenses", "المصروفات"],
    icon: Coins,
    screens: [
      s("M19-S1", "Expenses", "المصروفات", "/control/registers/expenses"),
      s("M19-S2", "Review, approval & payment", "المراجعة والاعتماد والسداد", "/control/registers/expenses/approvals"),
      s("M19-S3", "Recurring expenses", "المصروفات المتكررة", "/control/registers/recurring"),
    ],
  },
  {
    code: "M20",
    short: ["Ownership & rights", "الملكية والحقوق"],
    icon: Scale,
    screens: [
      s("M20-S1", "Ownership & rights register", "سجل الملكية والحقوق", "/control/registers/rights"),
      s("M20-S2", "Register documents", "مستندات السجلات", "/control/registers/documents"),
      s("M20-S3", "Register settings & permissions", "إعدادات السجلات وصلاحياتها", "/control/registers/settings"),
    ],
  },
];

// --------------------------------------------------------------------------- //
// Screens that are lists of records (one or more tabs over the datasets).
// --------------------------------------------------------------------------- //
export interface Tab {
  key: string;
  dataset: string;
  en?: string;
  ar?: string;
  params?: QueryParams;
  /** Row actions available on this tab. */
  actions?: "documents" | "exceptions" | "tickets";
}

export interface DataScreen {
  intro_en: string;
  intro_ar: string;
  tabs: Tab[];
  /** Related screens shown as shortcuts. */
  links?: { en: string; ar: string; to: string }[];
}

const t = (key: string, dataset: string, en?: string, ar?: string, params?: QueryParams, actions?: Tab["actions"]): Tab => ({
  key,
  dataset,
  en,
  ar,
  params,
  actions,
});

// The verification register shows who each party is and where its verification stands — not its money.
const KYB_COLUMNS = ["ref", "company", "contact", "email", "country", "status", "kyb", "applied", "approved"];

export const DATA_SCREENS: Record<string, DataScreen> = {
  "M02-S2": {
    intro_en: "Every investor. Open one for the 360° profile: identity, purchases, plans, holdings, wallet, withdrawals, certificates, documents and requests.",
    intro_ar: "كل المستثمرين. افتح أياً منهم لملفه الشامل: الهوية والمشتريات والخطط والحيازات والمحفظة والسحوبات والشهادات والمستندات والطلبات.",
    tabs: [t("investors", "investors")],
  },
  "M03-S1": {
    intro_en: "Verification status of every party (Sumsub for investors, business verification for companies), linked to each party's record.",
    intro_ar: "حالة التحقق لكل طرف (Sumsub للمستثمرين والتحقق التجاري للشركات) مربوطة بسجل كل طرف.",
    tabs: [
      t("investors", "investors", "Investors", "المستثمرون", { columns: ["ref", "name", "email", "residence", "nationality", "kyc", "kyc_approved", "joined"] }),
      t("developers", "developers", "Developers", "المطورون", { columns: KYB_COLUMNS }),
      t("owners", "owners", "Owners", "الملاك", { columns: KYB_COLUMNS }),
      t("brokers", "brokers", "Brokers", "الوسطاء", { columns: ["ref", "name", "email", "status", "license", "license_expiry", "applied"] }),
      t("lps", "lps", "Liquidity providers", "مزودو السيولة", { columns: ["ref", "company", "provider", "contact", "email", "country", "status", "kyb", "applied", "approved"] }),
      t("partners", "partners", "Partners", "الشركاء", { columns: KYB_COLUMNS }),
    ],
  },
  "M03-S2": {
    intro_en: "Every verification document with its type, dates, review status and archive status. Preview and download are permission-controlled and logged.",
    intro_ar: "كل مستندات التحقق بنوعها وتواريخها وحالة مراجعتها وحالة أرشفتها. المعاينة والتنزيل حسب الصلاحية ويُسجَّلان.",
    tabs: [t("documents", "documents", undefined, undefined, undefined, "documents")],
    links: [{ en: "Archiving settings", ar: "إعدادات الأرشفة", to: "/control/archive" }],
  },
  "M03-S3": {
    intro_en: "Documents with a copy kept at Capimax — open one to preview it. Every preview is recorded with the staff member's name and time.",
    intro_ar: "المستندات المحفوظ نسخها لدى كابيماكس — افتح أياً منها لمعاينته. كل معاينة تُسجَّل باسم الموظف ووقتها.",
    tabs: [t("documents", "documents", undefined, undefined, { filters: { archive: ["archived"] } }, "documents")],
  },
  "M03-S4": {
    intro_en: "Documents that are missing, expired, about to expire, or whose copy could not be retrieved.",
    intro_ar: "المستندات الناقصة أو المنتهية أو التي توشك على الانتهاء أو التي تعذّر استرجاع نسختها.",
    tabs: [
      // the party's current document only — an expired copy already replaced needs nothing
      t("expired", "documents", "Expired", "منتهية", { filters: { expired: true, current: true } }, "documents"),
      t("expiring", "documents", "Expiring soon", "تنتهي قريباً", { filters: { expiring: true, current: true } }, "documents"),
      t("failed", "documents", "Retrieval failed", "تعذّر الاسترجاع", { filters: { archive: ["failed"] } }, "documents"),
      t("sumsub", "documents", "Only at Sumsub", "متاحة لدى Sumsub فقط", { filters: { archive: ["provider_only"] } }, "documents"),
      t("no_docs", "investors", "Verified investors without documents", "مستثمرون متحقق منهم بلا مستندات", { filters: { kyc: ["approved"], no_documents: true }, columns: ["ref", "name", "email", "residence", "nationality", "kyc", "kyc_approved", "joined"] }),
      // M03-C6: every kind of party, not investors only
      t("no_docs_dev", "developers", "Approved developers without documents", "مطورون معتمدون بلا مستندات", { filters: { status: ["approved"], no_documents: true } }),
      t("no_docs_owner", "owners", "Approved owners without documents", "ملاك معتمدون بلا مستندات", { filters: { status: ["approved"], no_documents: true } }),
      t("no_docs_broker", "brokers", "Approved brokers without documents", "وسطاء معتمدون بلا مستندات", { filters: { status: ["approved"], no_documents: true } }),
      t("no_docs_lp", "lps", "Approved liquidity providers without documents", "مزودو سيولة معتمدون بلا مستندات", { filters: { status: ["approved"], no_documents: true } }),
      t("no_docs_partner", "partners", "Approved partners without documents", "شركاء معتمدون بلا مستندات", { filters: { status: ["approved"], no_documents: true } }),
      t("no_expiry", "documents", "No expiry date", "بلا تاريخ انتهاء", { dq: "document_no_expiry" }, "documents"),
    ],
  },
  "M04-S1": {
    intro_en: "Every property: location, project, developer, owners, construction and offering status, approved value, units offered / sold / remaining.",
    intro_ar: "كل العقارات: الموقع والمشروع والمطور والملاك وحالة الإنشاء والطرح والقيمة المعتمدة والوحدات المطروحة والمباعة والمتبقية.",
    tabs: [t("properties", "properties")],
  },
  "M04-S4": {
    intro_en: "Unit price across offering phases with the effective date of each price, the approved valuations, and the prices units changed hands at on the secondary market.",
    intro_ar: "سعر الوحدة عبر مراحل الطرح مع تاريخ سريان كل سعر، والتقييمات المعتمدة، والأسعار التي انتقلت بها الوحدات في السوق الثانوي.",
    tabs: [
      t("prices", "prices", "Offering prices", "أسعار الطرح"),
      t("valuations", "valuations", "Valuations", "التقييمات"),
      t("secondary", "secondary_deals", "Secondary-market prices", "أسعار السوق الثانوي", {
        filters: { status: ["completed"] }, columns: ["ref", "completed", "property", "units", "unit_price", "value"], sort: "-completed",
      }),
    ],
    links: [{ en: "Price history report (R-13)", ar: "تقرير سجل الأسعار (R-13)", to: "/control/reports/run/R-13" }],
  },
  "M05-S1": { intro_en: "Developers with their projects, properties and sales.", intro_ar: "المطورون بمشروعاتهم وعقاراتهم ومبيعاتهم.", tabs: [t("developers", "developers")] },
  "M05-S4": { intro_en: "Owners with their submitted and published properties.", intro_ar: "الملاك بعقاراتهم المقدمة والمنشورة.", tabs: [t("owners", "owners")] },
  "M05-S6": { intro_en: "Every listing request and its status.", intro_ar: "كل طلبات الإدراج وحالاتها.", tabs: [t("listing_requests", "listing_requests")] },
  "M06-S1": { intro_en: "Brokers with referral codes, referrals and commissions.", intro_ar: "الوسطاء برموز الإحالة والإحالات والعمولات.", tabs: [t("brokers", "brokers")] },
  "M06-S3": {
    intro_en: "Each referral and what resulted: the investors brokers referred with the purchases they made, and the properties brokers brought with their status and sales.",
    intro_ar: "كل إحالة وما نتج عنها: المستثمرون الذين أحالهم الوسطاء وعمليات الشراء التي قاموا بها، والعقارات التي قدّمها الوسطاء بحالتها ومبيعاتها.",
    tabs: [
      t("referrals", "referrals", "Referred investors", "المستثمرون المحالون"),
      t("properties", "broker_leads", "Referred properties", "العقارات المحالة", { filters: { kind: ["property"] } }),
      t("invitations", "broker_leads", "Client invitations", "دعوات العملاء", {
        filters: { kind: ["client"] },
        columns: ["broker", "name", "email", "status", "date"],
      }),
    ],
  },
  "M06-S4": {
    intro_en: "Commission per transaction: basis, rate, value and status — accrued → approved → paid, with what remains at each stage.",
    intro_ar: "العمولة لكل معاملة: الأساس والنسبة والقيمة والحالة — مستحقة ← معتمدة ← مدفوعة، مع المتبقي في كل مرحلة.",
    tabs: [
      t("all", "commissions", "All", "الكل"),
      t("accrued", "commissions", "Accrued", "مستحقة", { filters: { status: ["accrued"] } }),
      t("approved", "commissions", "Approved", "معتمدة", { filters: { status: ["approved"] } }),
      t("paid", "commissions", "Paid", "مدفوعة", { filters: { status: ["paid"] } }),
    ],
  },
  "M06-S5": {
    intro_en: "Commissions approved and awaiting payout, and those paid with date, account used and transfer reference.",
    intro_ar: "العمولات المعتمدة بانتظار الصرف والمصروفة بتاريخها والحساب المستخدم ومرجع التحويل.",
    tabs: [
      t("awaiting", "commissions", "Awaiting payout", "بانتظار الصرف", { filters: { status: ["approved"] } }),
      t("paid", "commissions", "Paid", "مصروفة", {
        filters: { status: ["paid"] },
        columns: ["ref", "broker", "property", "purchase", "commission", "paid_amount", "paid_at", "settlement", "payout", "bank"],
      }),
    ],
  },
  "M07-S2": {
    intro_en: "Every offer and deal on the secondary market.",
    intro_ar: "كل العروض والصفقات في السوق الثانوي.",
    tabs: [
      t("all", "secondary_deals", "All", "الكل"),
      t("open", "secondary_deals", "Open offers", "عروض مفتوحة", { filters: { status: ["listed", "pending"] } }),
      t("completed", "secondary_deals", "Completed deals", "صفقات مكتملة", { filters: { status: ["completed"] } }),
      t("plan", "secondary_deals", "Tied to an installment plan", "مرتبطة بخطة تقسيط", { filters: { plan: true } }),
    ],
  },
  "M08-S2": { intro_en: "Liquidity providers with status, documents and balances.", intro_ar: "مزودو السيولة بالحالة والمستندات والأرصدة.", tabs: [t("lps", "lps")] },
  "M08-S5": {
    intro_en:
      "Exit requests to the liquidity market. Incoming: every request received, newest first. Pending: listed and still valid, waiting for a provider. Executed: bought by a provider. Closed: cancelled, expired or past its validity without a sale.",
    intro_ar:
      "طلبات التخارج في سوق السيولة. الواردة: كل طلب ورد، الأحدث أولاً. المعلقة: معروضة وسارية بانتظار مزود. المنفذة: اشتراها مزود. المغلقة: أُلغيت أو انتهت أو انقضت صلاحيتها دون بيع.",
    tabs: [
      t("incoming", "lp_deals", "Incoming", "الواردة"),
      t("pending", "lp_deals", "Pending", "المعلقة", { filters: { open: true } }),
      t("executed", "lp_deals", "Executed", "المنفذة", { filters: { status: ["completed"] } }),
      t("closed", "lp_deals", "Closed without a sale", "المغلقة دون بيع", { filters: { closed: true } }),
      t("positions", "lp_positions", "Open positions", "المراكز المفتوحة", { filters: { open: true } }),
    ],
  },
  "M09-S2": {
    intro_en: "Every payment with the gateway operation and the events received for it.",
    intro_ar: "كل المدفوعات مع عملية البوابة والأحداث المستلمة لها.",
    tabs: [t("payments", "payments"), t("events", "gateway_events", "Gateway events", "أحداث البوابة")],
  },
  "M09-S3": {
    intro_en: "Wallet top-ups by card, crypto and bank transfer — kept apart from the amounts later allocated to buying units, which are listed on their own tab.",
    intro_ar: "شحن المحافظ بالبطاقة والكريبتو والتحويل البنكي — منفصلاً عن المبالغ المخصصة لاحقاً لشراء الوحدات، وهي في تبويب مستقل.",
    tabs: [
      t("deposits", "deposits", "Wallet top-ups", "شحن المحافظ"),
      t("allocated", "purchases", "Allocated to buying units (from the wallet)", "المخصص لشراء الوحدات (من المحفظة)", { filters: { channel: ["balance"], status: ["completed"] } }),
    ],
  },
  "M09-S4": {
    intro_en: "Withdrawal requests waiting to be executed — clients' and liquidity providers'.",
    intro_ar: "طلبات السحب بانتظار التنفيذ — للعملاء ولمزودي السيولة.",
    tabs: [
      t("pending", "withdrawals", "Clients", "العملاء", { filters: { status: ["pending", "processing"] } }),
      t("lp", "lp_transactions", "Liquidity providers", "مزودو السيولة", { filters: { type: ["withdrawal"], status: ["pending", "processing"] } }),
    ],
    links: [{ en: "Approvals queue", ar: "قائمة الاعتمادات", to: "/control/approvals" }],
  },
  "M09-S5": {
    intro_en: "Executed withdrawals: account actually used, amount, currency, dates and bank reference.",
    intro_ar: "السحوبات المنفذة: الحساب المستخدم فعلياً والمبلغ والعملة والتواريخ والمرجع البنكي.",
    tabs: [
      t("completed", "withdrawals", "Executed", "منفذة", { filters: { status: ["completed"] } }),
      t("lp", "lp_transactions", "Liquidity providers — executed", "مزودو السيولة — المنفذة", { filters: { type: ["withdrawal"], status: ["completed"] } }),
      t("failed", "withdrawals", "Failed", "فاشلة", { filters: { status: ["failed"] } }),
    ],
  },
  "M09-S7": {
    intro_en: "Stripe and NOWPayments notifications matched to platform payments — repeats, reversals and unreconciled operations. A notification sent again is normal (processing ignores the repeat); only Stripe re-sending the same event, a second charge for the same purchase, a reversal, a notification that could not be processed or money short beyond the tolerance is raised as an exception.",
    intro_ar: "إشعارات Stripe وNOWPayments مطابقة بمدفوعات المنصة — المكرر والمعكوس وغير المطابق. إعادة إرسال الإشعار أمر طبيعي (تتجاهل المعالجة التكرار)؛ ولا يُرفع استثناء إلا لإعادة Stripe إرسال الحدث نفسه، أو دفعة ثانية لعملية الشراء نفسها، أو عكس الدفعة، أو إشعار تعذرت معالجته، أو نقص في المبلغ يتجاوز الحد المسموح.",
    tabs: [
      t("events", "gateway_events", "All events", "كل الأحداث"),
      t("dup", "gateway_events", "Repeated notifications", "إشعارات مكررة", { filters: { duplicate: true } }),
      t("rev", "gateway_events", "Reversals", "معكوسة", { filters: { reversal: true } }),
      t("exc", "exceptions", "Gateway exceptions", "استثناءات البوابات", { filters: { kind: ["unlinked_payment", "duplicate_event", "reversed_payment", "amount_mismatch", "unhandled_event", "double_charge"], open_only: true, still_present: true } }, "exceptions"),
      t("runs", "recon_runs", "Reconciliation runs", "عمليات المطابقة", { filters: { kind: ["gateway"] } }),
    ],
  },
  "M10-S1": { intro_en: "Client wallets: balance, available and reserved.", intro_ar: "محافظ العملاء: الرصيد والمتاح والمحجوز.", tabs: [t("wallets", "wallets"), t("chain", "chain_wallets", "Blockchain wallets", "محافظ البلوكشين")] },
  "M10-S3": {
    intro_en: "Every credit and debit entry with its reference and the transaction that created it.",
    intro_ar: "كل قيود الإضافة والخصم بمرجعها والمعاملة التي أنشأتها.",
    tabs: [t("entries", "wallet_entries"), t("unlinked", "wallet_entries", "Not linked to a transaction", "غير مربوطة بمعاملة", { filters: { unlinked: true } })],
  },
  "M11-S1": { intro_en: "Smart contracts per property: network, address, deploy date, units.", intro_ar: "العقود الذكية لكل عقار: الشبكة والعنوان وتاريخ النشر والوحدات.", tabs: [t("contracts", "contracts")] },
  "M11-S3": {
    intro_en: "Mint, transfer and settlement transactions with their status and the internal record that created them.",
    intro_ar: "معاملات الإصدار والتحويل والتسوية بحالتها والسجل الداخلي الذي أنشأها.",
    tabs: [t("txs", "chain_txs")],
  },
  "M11-S4": {
    intro_en: "Internal holdings against the chain: differences, pending and failed transactions.",
    intro_ar: "الحيازات الداخلية مقابل البلوكشين: الفروقات والمعاملات المعلقة والفاشلة.",
    tabs: [
      t("diff", "exceptions", "Ownership differences", "فروقات الملكية", { filters: { kind: ["ownership_diff", "settlement_failed"] } }, "exceptions"),
      t("holdings", "holdings", "Internal holdings", "الحيازات الداخلية"),
      t("reads", "chain_reads", "Per wallet: record vs blockchain", "لكل محفظة: السجل مقابل البلوكشين"),
      t("contracts", "contracts", "Per contract: issued vs held", "لكل عقد: الصادر مقابل المملوك"),
      t("not_minted", "purchases", "Paid, units not issued", "مدفوعة ولم تصدر وحداتها", { filters: { status: ["completed"], minted: false } }),
      t("not_on_chain", "purchases", "Paid after the contract, not issued on-chain", "مدفوعة بعد نشر العقد ولم تصدر على البلوكشين", { filters: { status: ["completed"], issued_here: true, on_chain: false, has_contract: true } }),
      t("failed", "purchases", "Pending / failed purchases (refunds apart)", "عمليات شراء معلقة أو فاشلة (دون المستردة)", { filters: { status: ["pending", "processing", "failed"], refunded: false } }),
      t("txs", "chain_txs", "Recorded on-chain transactions", "المعاملات المسجلة على البلوكشين"),
      t("runs", "recon_runs", "Reconciliation runs", "عمليات المطابقة", { filters: { kind: ["onchain"] } }),
    ],
  },
  "M11-S5": { intro_en: "Certificates issued, each linked to investor, property and purchase / transfer.", intro_ar: "الشهادات الصادرة، كل منها مربوطة بالمستثمر والعقار وعملية الشراء أو التحويل.", tabs: [t("certificates", "certificates")] },
  "M11-S6": {
    intro_en: "Completed investments without an issued certificate.",
    intro_ar: "الاستثمارات المكتملة بلا شهادة صادرة.",
    tabs: [t("pending", "pending_certificates")],
  },
  "M12-S1": {
    intro_en: "Installment plans and every installment: due, paid, outstanding and overdue.",
    intro_ar: "خطط التقسيط وكل قسط: المستحق والمدفوع والمتبقي والمتأخر.",
    tabs: [
      t("plans", "installment_plans", "Plans", "الخطط"),
      t("installments", "installments", "Installments", "الأقساط"),
      t("overdue", "installments", "Overdue", "متأخرة", { filters: { overdue: true } }),
      t("collected", "installments", "Collected", "المحصّلة", { filters: { status: ["paid"] }, sort: "-paid_at" }),
    ],
  },
  "M12-S2": {
    intro_en: "Distributions per property and each investor's payout.",
    intro_ar: "التوزيعات لكل عقار وما صُرف لكل مستثمر.",
    tabs: [t("distributions", "distributions", "Distributions", "التوزيعات"), t("payouts", "distribution_payouts", "Payouts", "المدفوعات للمستثمرين"), t("rent", "rent_periods", "Rent collected vs distributed", "الإيجار المحصل مقابل الموزع")],
  },
  "M12-S3": {
    intro_en: "Unit and balance transfers and gifts, and the certificates they issued.",
    intro_ar: "تحويلات الوحدات والأرصدة والهدايا، والشهادات الصادرة عنها.",
    tabs: [
      t("all", "transfers", "All", "الكل"),
      t("units", "transfers", "Units", "الوحدات", { filters: { asset: ["units"] } }),
      t("cash", "transfers", "Wallet amounts", "مبالغ المحافظ", { filters: { asset: ["cash"] } }),
      t("waiting", "transfers", "Waiting to go out", "بانتظار التسليم", { filters: { status: ["scheduled", "waiting"] } }),
      t("certificates", "certificates", "Certificates", "الشهادات"),
    ],
  },
  "M12-S4": {
    intro_en: "Family accounts, beneficiaries and inheritance claims.",
    intro_ar: "الحسابات العائلية والمستفيدون ومطالبات الإرث.",
    tabs: [t("family", "family_accounts", "Family accounts", "الحسابات العائلية"), t("beneficiaries", "beneficiaries", "Beneficiaries", "المستفيدون"), t("claims", "estate_claims", "Claims", "المطالبات")],
  },
  "M12-S5": {
    intro_en: "Requests and support: requester, date, status, owner, handling time and linked transaction.",
    intro_ar: "الطلبات والدعم: مقدم الطلب والتاريخ والحالة والمسؤول ومدة المعالجة والمعاملة المرتبطة.",
    tabs: [
      t("open", "tickets", "Open", "مفتوحة", { filters: { open: true } }, "tickets"),
      t("unassigned", "tickets", "Without an owner", "بلا مسؤول", { filters: { open: true, assignee: true } }, "tickets"),
      t("all", "tickets", "All", "الكل", undefined, "tickets"),
    ],
  },
  "M15-S3": {
    intro_en: "Who did what and when, with the record reference and the values before and after.",
    intro_ar: "من فعل ماذا ومتى، مع مرجع السجل والقيم قبل وبعد.",
    tabs: [t("audit", "audit")],
  },
  "M15-S4": {
    intro_en: "Every preview and download of sensitive documents, every sensitive record opened and every report exported.",
    intro_ar: "كل معاينة وتنزيل للمستندات الحساسة، وكل سجل حساس فُتح، وكل تقرير صُدّر.",
    tabs: [t("access", "access_log")],
  },
};

export function moduleOf(code: string) {
  return MODULES.find((m) => m.code === code.slice(0, 3));
}

export function screenByCode(code: string): Screen | undefined {
  for (const m of MODULES) {
    const x = m.screens.find((sc) => sc.code === code);
    if (x) return x;
  }
  return undefined;
}

/** Entities that can be picked to open their profile (M0x "profile" screens). */
export const PICKERS: Record<string, { dataset: string; en: string; ar: string; module: string }> = {
  property: { dataset: "properties", en: "Property profile", ar: "ملف العقار", module: "M04" },
  developer: { dataset: "developers", en: "Developer profile", ar: "ملف المطور", module: "M05" },
  owner: { dataset: "owners", en: "Owner profile", ar: "ملف المالك", module: "M05" },
  broker: { dataset: "brokers", en: "Broker profile", ar: "ملف الوسيط", module: "M06" },
  secondary_deal: { dataset: "secondary_deals", en: "Deal profile", ar: "ملف الصفقة", module: "M07" },
  lp: { dataset: "lps", en: "Provider profile", ar: "ملف المزود", module: "M08" },
  wallet: { dataset: "wallets", en: "Wallet statement", ar: "كشف المحفظة", module: "M10" },
  contract: { dataset: "contracts", en: "Contract profile", ar: "ملف العقد", module: "M11" },
};

/**
 * M15-C1 / RL: a screen the role cannot open is not in its menu. Mirrors the server: every figures screen
 * (dashboards, markets, finance, reports, quality, history, packs, rental returns) needs at least masked
 * figures; the audit trail and the access log need figures in view (datasets `requires`).
 */
const NUMBER_ROUTES = ["/control/dashboard", "/control/kpis", "/control/markets", "/control/finance", "/control/reports",
  "/control/quality", "/control/history", "/control/packs", "/control/rent-periods", "/control/wallets/compare"];
const SCREEN_NEEDS: Record<string, [Capability, Level]> = { "M15-S3": ["numbers", "view"], "M15-S4": ["numbers", "view"] };

/** The register a register screen belongs to ("any" = shown to a role with any register). */
const REGISTER_ROUTES: [string, string, string][] = [
  ["/control/registers/fees/import", "fees", "edit"],
  ["/control/registers/fees", "fees", "view"],
  ["/control/registers/providers", "fees", "view"],
  ["/control/registers/assets", "assets", "view"],
  ["/control/registers/expenses", "expenses", "view"],
  ["/control/registers/recurring", "expenses", "view"],
  ["/control/registers/rights", "rights", "view"],
  ["/control/registers/alerts", "any", "view"],
  ["/control/registers/documents", "any", "view"],
  ["/control/registers/settings", "gm", "view"],
];

export function screenVisible(sc: Screen, can: (cap: Capability, min?: Level) => boolean, grant?: { role: string; registers?: Record<string, string[]> }): boolean {
  if (sc.to.startsWith("/control/registers/")) {
    const hit = REGISTER_ROUTES.find(([r]) => sc.to === r || sc.to.startsWith(r + "/") || sc.to.startsWith(r + "?"));
    const regs = grant?.registers ?? {};
    if (!hit) return false;
    if (hit[1] === "gm") return grant?.role === "general_manager";
    if (hit[1] === "any") return Object.values(regs).some((a) => a.includes("view"));
    return !!regs[hit[1]]?.includes(hit[2]);
  }
  const need = SCREEN_NEEDS[sc.code];
  if (need && !can(need[0], need[1])) return false;
  if (NUMBER_ROUTES.some((r) => sc.to === r || sc.to.startsWith(r + "/") || sc.to.startsWith(r + "?"))) return can("numbers", "masked");
  return true;
}

