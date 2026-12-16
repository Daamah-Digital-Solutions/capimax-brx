import { useEffect, useState } from "react";
import { Download, Loader2, Plus, Shield, Trash2, UserRound } from "lucide-react";
import { toast } from "sonner";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useLanguage } from "@/contexts/LanguageContext";
import { transfersApi, type BeneficiaryRow } from "@/integrations/api/client";

const blank = (): BeneficiaryRow => ({
  full_name: "", email: "", relationship: "", date_of_birth: null, nationality: "", id_type: "",
  id_number: "", phone: "", country: "", city: "", address: "", percent: 0,
});

const RELATIONSHIPS: [string, string, string][] = [
  ["spouse", "Spouse", "زوج / زوجة"],
  ["son", "Son", "ابن"],
  ["daughter", "Daughter", "ابنة"],
  ["father", "Father", "أب"],
  ["mother", "Mother", "أم"],
  ["brother", "Brother", "أخ"],
  ["sister", "Sister", "أخت"],
  ["grandchild", "Grandchild", "حفيد / حفيدة"],
  ["other", "Other relative", "قريب آخر"],
];
const ID_TYPES: [string, string, string][] = [
  ["national_id", "National ID", "بطاقة هوية وطنية"],
  ["passport", "Passport", "جواز سفر"],
  ["residence_permit", "Residence permit", "إقامة"],
];

const selectClass =
  "flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm ring-offset-background " +
  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2";

/** The first required field this row is missing, in the reader's language (null when complete). */
function missingField(r: BeneficiaryRow, ar: boolean): string | null {
  const today = new Date().toISOString().slice(0, 10);
  if (!r.full_name.trim()) return ar ? "الاسم الكامل" : "full name";
  if (!RELATIONSHIPS.some(([v]) => v === r.relationship)) return ar ? "صلة القرابة" : "relationship";
  if (!r.date_of_birth || r.date_of_birth >= today) return ar ? "تاريخ الميلاد" : "date of birth";
  if (!r.nationality.trim()) return ar ? "الجنسية" : "nationality";
  if (!ID_TYPES.some(([v]) => v === r.id_type)) return ar ? "نوع وثيقة الهوية" : "identity document type";
  if (r.id_number.trim().length < 4) return ar ? "رقم وثيقة الهوية" : "identity document number";
  if ((r.phone.match(/\d/g) || []).length < 7) return ar ? "رقم الهاتف مع رمز الدولة" : "phone number with country code";
  if (!/^\S+@\S+\.\S+$/.test(r.email.trim())) return ar ? "البريد الإلكتروني" : "email";
  if (!(Number(r.percent) > 0)) return ar ? "النسبة" : "share";
  return null;
}

const isEmpty = (r: BeneficiaryRow) =>
  ![r.full_name, r.email, r.nationality, r.id_number, r.phone, r.date_of_birth ?? ""].some((v) => v.trim());

/**
 * Name who inherits your free property units and wallet, and in what share (≤ 100%), with each
 * beneficiary's identity and contact details so staff can match the person who later claims.
 * Saving issues a numbered certificate (CPB-XXXX-XXXX); a beneficiary quotes it with a death
 * certificate to claim, and after review the estate is divided in these shares.
 */
export function BeneficiariesDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const { isRTL } = useLanguage();
  const [rows, setRows] = useState<BeneficiaryRow[]>([]);
  const [cert, setCert] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const fill = (list: BeneficiaryRow[]) =>
    list.length ? list.map((r) => ({ ...blank(), ...r, date_of_birth: r.date_of_birth || null })) : [blank()];

  useEffect(() => {
    if (!open) return;
    transfersApi
      .beneficiaries()
      .then((p) => {
        setRows(fill(p.beneficiaries));
        setCert(p.certificate_number);
      })
      .catch(() => setRows([blank()]));
  }, [open]);

  const total = rows.reduce((s, r) => s + (Number(r.percent) || 0), 0);
  const update = (i: number, patch: Partial<BeneficiaryRow>) =>
    setRows((rs) => rs.map((r, j) => (j === i ? { ...r, ...patch } : r)));

  const save = async () => {
    const filled = rows.filter((r) => !isEmpty(r));
    for (const [i, r] of filled.entries()) {
      const miss = missingField(r, isRTL);
      if (miss) {
        const who = r.full_name.trim() || (isRTL ? `المستفيد ${i + 1}` : `Beneficiary ${i + 1}`);
        toast.error(isRTL ? `${who}: أكمل ${miss}` : `${who}: complete the ${miss}`);
        return;
      }
    }
    setBusy(true);
    try {
      const p = await transfersApi.saveBeneficiaries(
        filled.map((r) => ({ ...r, percent: Number(r.percent) || 0 })),
      );
      setRows(fill(p.beneficiaries));
      setCert(p.certificate_number);
      toast.success(isRTL ? "تم حفظ المستفيدين" : "Beneficiaries saved");
    } catch (e: any) {
      toast.error(e?.message || (isRTL ? "تعذّر الحفظ" : "Could not save"));
    } finally {
      setBusy(false);
    }
  };

  const download = async () => {
    try {
      await transfersApi.certificatePdf();
    } catch (e: any) {
      toast.error(e?.message || (isRTL ? "تعذّر التنزيل" : "Download failed"));
    }
  };

  const field = (label: string, required: boolean, control: React.ReactNode, wide = false) => (
    <div className={wide ? "space-y-1.5 sm:col-span-2" : "space-y-1.5"}>
      <Label className="text-xs text-muted-foreground">
        {label}
        {required && <span className="text-destructive ms-0.5">*</span>}
      </Label>
      {control}
    </div>
  );

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent dir={isRTL ? "rtl" : "ltr"} className="max-w-2xl max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Shield className="w-5 h-5 text-blue-600" />
            {isRTL ? "المستفيدون" : "Beneficiaries"}
          </DialogTitle>
          <DialogDescription>
            {isRTL
              ? "بعد مراجعة شهادة الوفاة تُقسَّم وحداتك الحرة ورصيد محفظتك بهذه النسب، ويستلم كل مستفيد نصيبه بعد توثيق هويته. أدخل بيانات كل مستفيد كما في وثيقة هويته."
              : "After a death certificate is reviewed, your free units and wallet balance are divided in these shares; each beneficiary receives theirs once verified. Enter each beneficiary's details as they appear on their identity document."}
          </DialogDescription>
        </DialogHeader>

        {cert && (
          <div className="flex items-center justify-between gap-3 p-3 rounded-lg border border-blue-500/30 bg-blue-500/5">
            <div>
              <div className="text-xs text-muted-foreground">{isRTL ? "رقم الشهادة" : "Certificate number"}</div>
              <div className="font-mono font-semibold" dir="ltr">{cert}</div>
            </div>
            <Button size="sm" variant="outline" onClick={download} className="gap-2">
              <Download className="w-4 h-4" />
              PDF
            </Button>
          </div>
        )}

        <div className="space-y-4">
          {rows.map((r, i) => (
            <div key={i} className="rounded-xl border border-border p-4 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 font-semibold text-sm">
                  <UserRound className="w-4 h-4 text-primary" />
                  {r.full_name.trim() || (isRTL ? `المستفيد ${i + 1}` : `Beneficiary ${i + 1}`)}
                </div>
                <Button size="icon" variant="ghost" aria-label={isRTL ? "حذف المستفيد" : "Remove beneficiary"}
                  onClick={() => setRows((rs) => (rs.length > 1 ? rs.filter((_, j) => j !== i) : [blank()]))}>
                  <Trash2 className="w-4 h-4" />
                </Button>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                {field(isRTL ? "الاسم الكامل (كما في الهوية)" : "Full name (as on the ID)", true,
                  <Input value={r.full_name} onChange={(e) => update(i, { full_name: e.target.value })} />, true)}
                {field(isRTL ? "صلة القرابة" : "Relationship", true,
                  <select className={selectClass} value={r.relationship}
                    onChange={(e) => update(i, { relationship: e.target.value })}>
                    <option value="">{isRTL ? "اختر" : "Choose"}</option>
                    {RELATIONSHIPS.map(([v, en, ar]) => <option key={v} value={v}>{isRTL ? ar : en}</option>)}
                  </select>)}
                {field(isRTL ? "تاريخ الميلاد" : "Date of birth", true,
                  <Input type="date" dir="ltr" value={r.date_of_birth ?? ""}
                    max={new Date().toISOString().slice(0, 10)}
                    onChange={(e) => update(i, { date_of_birth: e.target.value || null })} />)}
                {field(isRTL ? "الجنسية" : "Nationality", true,
                  <Input value={r.nationality} onChange={(e) => update(i, { nationality: e.target.value })} />)}
                {field(isRTL ? "نوع وثيقة الهوية" : "Identity document", true,
                  <select className={selectClass} value={r.id_type}
                    onChange={(e) => update(i, { id_type: e.target.value })}>
                    <option value="">{isRTL ? "اختر" : "Choose"}</option>
                    {ID_TYPES.map(([v, en, ar]) => <option key={v} value={v}>{isRTL ? ar : en}</option>)}
                  </select>)}
                {field(isRTL ? "رقم الوثيقة" : "Document number", true,
                  <Input dir="ltr" value={r.id_number} onChange={(e) => update(i, { id_number: e.target.value })} />)}
                {field(isRTL ? "الهاتف (مع رمز الدولة)" : "Phone (with country code)", true,
                  <Input dir="ltr" type="tel" placeholder="+20 100 000 0000" value={r.phone}
                    onChange={(e) => update(i, { phone: e.target.value })} />)}
                {field(isRTL ? "البريد الإلكتروني" : "Email", true,
                  <Input dir="ltr" type="email" value={r.email} onChange={(e) => update(i, { email: e.target.value })} />)}
                {field(isRTL ? "الدولة" : "Country", false,
                  <Input value={r.country} onChange={(e) => update(i, { country: e.target.value })} />)}
                {field(isRTL ? "المدينة" : "City", false,
                  <Input value={r.city} onChange={(e) => update(i, { city: e.target.value })} />)}
                {field(isRTL ? "العنوان" : "Address", false,
                  <Input value={r.address} onChange={(e) => update(i, { address: e.target.value })} />, true)}
                {field(isRTL ? "النسبة من التركة" : "Share of the estate", true,
                  <div className="relative">
                    <Input type="number" min={0} max={100} value={r.percent || ""}
                      onChange={(e) => update(i, { percent: Number(e.target.value) })} />
                    <span className="absolute end-3 top-1/2 -translate-y-1/2 text-xs text-muted-foreground">%</span>
                  </div>)}
              </div>
            </div>
          ))}
          <div className="flex items-center justify-between">
            <Button size="sm" variant="ghost" className="gap-1" disabled={rows.length >= 20}
              onClick={() => setRows((rs) => [...rs, blank()])}>
              <Plus className="w-4 h-4" />
              {isRTL ? "إضافة مستفيد" : "Add beneficiary"}
            </Button>
            <span className={total > 100 ? "text-sm text-destructive" : "text-sm text-muted-foreground"}>
              {isRTL ? "الإجمالي" : "Total"}: {total}%
            </span>
          </div>
        </div>

        <DialogFooter className="gap-2">
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            {isRTL ? "إغلاق" : "Close"}
          </Button>
          <Button onClick={save} disabled={busy || total > 100}>
            {busy && <Loader2 className="w-4 h-4 me-2 animate-spin" />}
            {isRTL ? "حفظ" : "Save"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
