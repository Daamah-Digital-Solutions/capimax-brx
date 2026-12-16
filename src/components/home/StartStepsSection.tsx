import { ArrowLeft, ArrowRight, BadgeCheck, Building2, UserPlus, Wallet } from "lucide-react";
import { Link } from "react-router-dom";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useLanguage } from "@/contexts/LanguageContext";

/**
 * "Start here": the four steps from a first visit to a first investment, right under the hero so a
 * new visitor knows where to begin (the full guide stays at /how-it-works). Each step opens the
 * page where it is done.
 */
const STEPS = [
  {
    icon: UserPlus,
    href: "/auth",
    en: ["Create your account", "Sign up with your email or Google in under a minute.", "Create account"],
    ar: ["أنشئ حسابك", "سجّل ببريدك الإلكتروني أو بحساب Google في أقل من دقيقة.", "إنشاء حساب"],
  },
  {
    icon: BadgeCheck,
    href: "/kyc",
    en: ["Verify your identity", "A short identity check (KYC), done once, keeps every investment secure.", "Verify identity"],
    ar: ["وثّق هويتك", "تحقق قصير من الهوية (KYC) مرة واحدة فقط، لحماية كل استثماراتك.", "توثيق الهوية"],
  },
  {
    icon: Wallet,
    href: "/wallet",
    en: ["Fund your wallet", "Add funds to your Capimax wallet with the payment method that suits you.", "Open wallet"],
    ar: ["اشحن محفظتك", "أضف رصيدًا إلى محفظتك في كابيماكس بوسيلة الدفع التي تناسبك.", "فتح المحفظة"],
  },
  {
    icon: Building2,
    href: "/marketplace",
    en: ["Invest in a property", "Choose a property and own units of it, paid in full or in installments.", "Browse properties"],
    ar: ["استثمر في عقار", "اختر عقارًا وتملّك وحدات فيه، بالدفع الكامل أو بالتقسيط.", "تصفح العقارات"],
  },
] as const;

export function StartStepsSection() {
  const { language, isRTL } = useLanguage();
  const ar = language === "ar";
  const Arrow = isRTL ? ArrowLeft : ArrowRight;

  return (
    <section className="py-16 md:py-20 bg-background" aria-labelledby="start-steps-title">
      <div className="container">
        <div className="max-w-3xl mx-auto text-center mb-10 md:mb-12">
          <Badge variant="gold" className="mb-4">{ar ? "ابدأ من هنا" : "Start here"}</Badge>
          <h2 id="start-steps-title" className="font-display text-3xl md:text-4xl font-bold text-foreground mb-4">
            {ar ? "ابدأ الاستثمار في 4 خطوات" : "Start investing in 4 steps"}
          </h2>
          <p className="text-lg text-muted-foreground">
            {ar
              ? "من إنشاء الحساب إلى أول استثمار لك، هذا كل ما تحتاجه."
              : "From creating your account to your first investment, this is all it takes."}
          </p>
        </div>

        <ol className="relative grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-5">
          {STEPS.map((s, i) => {
            const [title, text, action] = ar ? s.ar : s.en;
            const Icon = s.icon;
            return (
              <li
                key={s.href}
                className="relative flex flex-col rounded-2xl border border-border bg-card p-6 shadow-sm transition-shadow hover:shadow-md"
              >
                <div className="flex items-center justify-between mb-5">
                  <div className="w-12 h-12 rounded-xl bg-primary/10 flex items-center justify-center">
                    <Icon className="w-6 h-6 text-primary" />
                  </div>
                  <span className="font-display text-4xl font-bold text-primary/20 leading-none" aria-hidden="true">
                    {i + 1}
                  </span>
                </div>
                <div className="text-xs font-semibold uppercase tracking-wide text-primary mb-1">
                  {ar ? `الخطوة ${i + 1}` : `Step ${i + 1}`}
                </div>
                <h3 className="text-lg font-semibold text-foreground mb-2">{title}</h3>
                <p className="text-sm text-muted-foreground mb-5 flex-1">{text}</p>
                <Button asChild variant="outline" size="sm" className="self-start gap-2">
                  <Link to={s.href}>
                    {action}
                    <Arrow className="w-4 h-4" />
                  </Link>
                </Button>
                {i < STEPS.length - 1 && (
                  <div
                    className="hidden lg:flex absolute top-1/2 -translate-y-1/2 -end-[14px] z-10 w-7 h-7 rounded-full bg-background border border-border items-center justify-center"
                    aria-hidden="true"
                  >
                    <Arrow className="w-3.5 h-3.5 text-primary" />
                  </div>
                )}
              </li>
            );
          })}
        </ol>

        <div className="text-center mt-8">
          <Link to="/how-it-works" className="inline-flex items-center gap-2 text-sm font-medium text-primary hover:underline">
            {ar ? "اقرأ الدليل الكامل: كيف تعمل المنصة" : "Read the full guide: how the platform works"}
            <Arrow className="w-4 h-4" />
          </Link>
        </div>
      </div>
    </section>
  );
}
