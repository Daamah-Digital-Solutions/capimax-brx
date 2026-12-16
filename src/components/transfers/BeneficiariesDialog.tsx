import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertCircle,
  CheckCircle2,
  Clock,
  Download,
  ExternalLink,
  Eye,
  FileText,
  IdCard,
  Loader2,
  Lock,
  Pencil,
  ScrollText,
  Shield,
  Trash2,
  Upload,
  UserPlus,
  X,
} from "lucide-react";
import { toast } from "sonner";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Progress } from "@/components/ui/progress";
import { Slider } from "@/components/ui/slider";
import { Textarea } from "@/components/ui/textarea";
import { useLanguage } from "@/contexts/LanguageContext";
import { cn } from "@/lib/utils";
import {
  transfersApi,
  type BeneficiaryDocument,
  type BeneficiaryInput,
  type BeneficiaryRole,
  type BeneficiaryRow,
  type BeneficiaryScope,
  type BeneficiaryTrigger,
} from "@/integrations/api/client";

// The holder's beneficiary register — the same register as Capimax PropShare's: each person with
// a copy of their identity document, editable at any time, and a certificate of their own to
// download; what they present, with their own identity document, when they claim.

type L = [en: string, ar: string];

const ROLES: Record<BeneficiaryRole, { label: L; tone: string }> = {
  beneficiary: { label: ["Beneficiary", "مستفيد"], tone: "bg-primary/10 text-primary" },
  heir: { label: ["Heir", "وريث"], tone: "bg-amber-500/10 text-amber-600 dark:text-amber-400" },
  authorized: { label: ["Authorized Person", "شخص مفوَّض"], tone: "bg-blue-500/10 text-blue-600 dark:text-blue-400" },
  legal: { label: ["Legal Representative", "ممثل قانوني"], tone: "bg-slate-500/10 text-slate-600 dark:text-slate-400" },
};

const TRIGGERS: Record<BeneficiaryTrigger, { label: L; icon: typeof Lock }> = {
  death: { label: ["On verified death", "عند ثبوت الوفاة"], icon: Shield },
  inactivity_1y: { label: ["After 12 months inactivity", "بعد 12 شهرًا من عدم النشاط"], icon: Clock },
  authorized: { label: ["Authorized transfer event", "حدث نقل مفوَّض"], icon: ScrollText },
  manual: { label: ["Manual / on request", "يدويًا / عند الطلب"], icon: Pencil },
};

const SCOPES: Record<BeneficiaryScope, L> = {
  ownership: ["Ownership Rights", "حقوق الملكية"],
  passive_income: ["Passive Income", "الدخل السلبي"],
  rental_returns: ["Rental Returns", "عوائد الإيجار"],
  wallet: ["Wallet Balance", "رصيد المحفظة"],
  portfolio: ["Full Portfolio", "المحفظة الاستثمارية كاملة"],
};

const ID_TYPES: Record<string, L> = {
  Passport: ["Passport", "جواز سفر"],
  "National ID": ["National ID", "بطاقة هوية وطنية"],
  "Trade License": ["Trade License", "رخصة تجارية"],
};

// copies of one person's identity document (the server's own limit)
const MAX_ID_FILES = 4;
const MAX_ID_BYTES = 10 * 1024 * 1024;
const ID_ACCEPT = ".pdf,.png,.jpg,.jpeg,.webp,application/pdf,image/png,image/jpeg,image/webp";

const EMPTY_FORM: BeneficiaryInput = {
  full_name: "",
  relationship: "",
  role: "beneficiary",
  email: "",
  phone: "",
  id_type: "Passport",
  id_number: "",
  percent: 10,
  notes: "",
  trigger: "death",
  scope: ["ownership"],
};

const errorText = (e: unknown, fallback: string) => (e instanceof Error && e.message ? e.message : fallback);

function saveBlob(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export function BeneficiariesDialog({ open, onOpenChange }: Props) {
  const { language, isRTL } = useLanguage();
  const ar = language === "ar";
  const t = (l: L) => (ar ? l[1] : l[0]);
  const dir = isRTL ? "rtl" : "ltr";

  const [beneficiaries, setBeneficiaries] = useState<BeneficiaryRow[]>([]);
  const [loading, setLoading] = useState(false);
  const locked = beneficiaries.some((b) => b.locked);
  const totalAllocated = beneficiaries.reduce((s, b) => s + b.percent, 0);

  const refetch = useCallback(async () => {
    try {
      const p = await transfersApi.beneficiaries();
      setBeneficiaries(p.beneficiaries);
    } catch (e) {
      toast.error(errorText(e, ar ? "تعذّر تحميل المستفيدين" : "Could not load beneficiaries"));
    }
  }, [ar]);

  useEffect(() => {
    if (!open) return;
    setLoading(true);
    refetch().finally(() => setLoading(false));
  }, [open, refetch]);

  // ── add / edit dialog ──────────────────────────────────────────────────────
  const [formOpen, setFormOpen] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [form, setForm] = useState<BeneficiaryInput>(EMPTY_FORM);
  const [queued, setQueued] = useState<File[]>([]);
  const [saving, setSaving] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const editing = beneficiaries.find((b) => b.id === editingId) ?? null;
  // the share the others already hold: this person can take what is left
  const othersAllocated = totalAllocated - (editing?.percent ?? 0);
  const savedDocs = editing?.documents ?? [];

  const openAdd = () => {
    setEditingId(null);
    setForm({ ...EMPTY_FORM, percent: Math.min(10, Math.max(0, 100 - totalAllocated)) });
    setQueued([]);
    setFormOpen(true);
  };
  const openEdit = (b: BeneficiaryRow) => {
    setEditingId(b.id);
    setForm({
      full_name: b.full_name,
      relationship: b.relationship,
      role: b.role,
      email: b.email,
      phone: b.phone,
      id_type: b.id_type,
      id_number: b.id_number,
      percent: b.percent,
      notes: b.notes,
      trigger: b.trigger,
      scope: b.scope,
    });
    setQueued([]);
    setFormOpen(true);
  };
  const closeForm = () => {
    setFormOpen(false);
    setEditingId(null);
    setQueued([]);
  };

  const toggleScope = (s: BeneficiaryScope) =>
    setForm((f) => ({ ...f, scope: f.scope.includes(s) ? f.scope.filter((x) => x !== s) : [...f.scope, s] }));

  const chooseFiles = (list: FileList | null) => {
    const chosen = Array.from(list ?? []);
    if (fileInput.current) fileInput.current.value = ""; // the same file can be chosen again
    const room = MAX_ID_FILES - savedDocs.length - queued.length;
    const accepted: File[] = [];
    for (const file of chosen) {
      const ext = file.name.split(".").pop()?.toLowerCase() ?? "";
      if (!["pdf", "png", "jpg", "jpeg", "webp"].includes(ext)) {
        toast.error(ar ? "لم يُضف الملف: ارفع صورة (JPG أو PNG أو WebP) أو PDF." : "File not added: upload a photo (JPG, PNG or WebP) or a PDF.");
      } else if (file.size > MAX_ID_BYTES) {
        toast.error(ar ? "لم يُضف الملف: الحد الأقصى 10 ميجابايت." : "File not added: it is larger than 10 MB.");
      } else if (accepted.length >= room) {
        toast.error(
          ar ? `لم يُضف الملف: ${MAX_ID_FILES} ملفات على الأكثر لكل شخص.` : `File not added: at most ${MAX_ID_FILES} files per person.`,
        );
        break;
      } else {
        accepted.push(file);
      }
    }
    if (accepted.length) setQueued((q) => [...q, ...accepted]);
  };

  const submit = async () => {
    if (!form.full_name.trim() || !form.relationship.trim()) {
      toast.error(ar ? "بيانات ناقصة: أضف الاسم الكامل وصلة القرابة." : "Missing info: add full name and relationship.");
      return;
    }
    if (form.email.trim() && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(form.email.trim())) {
      toast.error(ar ? "أدخل بريدًا إلكترونيًا صحيحًا، أو اتركه فارغًا." : "Enter a valid email address, or leave it empty.");
      return;
    }
    const remaining = 100 - othersAllocated;
    if (form.percent > remaining) {
      toast.error(
        ar ? `النسبة تتجاوز 100%: المتبقي ${remaining}% فقط.` : `Allocation exceeds 100%: only ${remaining}% remaining to allocate.`,
      );
      return;
    }
    setSaving(true);
    const wasEditing = Boolean(editingId);
    try {
      const body = {
        ...form,
        full_name: form.full_name.trim(),
        relationship: form.relationship.trim(),
        email: form.email.trim(),
      };
      const saved = editingId ? await transfersApi.updateBeneficiary(editingId, body) : await transfersApi.addBeneficiary(body);
      // the record is saved; its files follow one by one, so one bad file loses nothing else
      const failed: string[] = [];
      for (const file of queued) {
        try {
          await transfersApi.addBeneficiaryDocument(saved.id, file);
        } catch (e) {
          failed.push(`${file.name}: ${errorText(e, ar ? "تعذّر رفعه" : "could not be uploaded")}`);
        }
      }
      closeForm();
      await refetch();
      if (failed.length) {
        toast.error(ar ? "تم الحفظ، لكن لم يُرفع أحد الملفات" : "Saved, but a file was not uploaded", { description: failed.join(" ") });
      } else if (wasEditing) {
        toast.success(ar ? "تم تحديث المستفيد" : "Beneficiary updated", {
          description: ar
            ? "حمّل شهادته من جديد: النسخة الأقدم تُظهر الإصدار السابق."
            : "Download their certificate again: an earlier copy shows the previous version.",
        });
      } else {
        toast.success(ar ? "تمت إضافة المستفيد" : "Beneficiary added", {
          description: ar ? "يمكنك تحميل شهادته من بطاقته." : "You can download their certificate from their card.",
        });
      }
    } catch (e) {
      toast.error(ar ? "تعذّر حفظ المستفيد" : "Could not save beneficiary", {
        description: errorText(e, ar ? "حاول مرة أخرى." : "Please try again."),
      });
    } finally {
      setSaving(false);
    }
  };

  // ── documents already saved (edit dialog) ──────────────────────────────────
  const [removingDoc, setRemovingDoc] = useState<string | null>(null);
  const removeDocument = async (id: string, docId: string) => {
    setRemovingDoc(docId);
    try {
      await transfersApi.removeBeneficiaryDocument(id, docId);
      await refetch();
    } catch (e) {
      toast.error(ar ? "تعذّر حذف الملف" : "Could not remove the file", { description: errorText(e, "") });
    } finally {
      setRemovingDoc(null);
    }
  };
  const viewDocument = async (id: string, doc: BeneficiaryDocument) => {
    try {
      const url = URL.createObjectURL(await transfersApi.beneficiaryDocument(id, doc.id));
      window.open(url, "_blank", "noopener");
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (e) {
      toast.error(ar ? "تعذّر فتح الملف" : "Could not open the file", { description: errorText(e, "") });
    }
  };

  // ── certificate ─────────────────────────────────────────────────────────────
  const [issuing, setIssuing] = useState<string | null>(null);
  const downloadCertificate = async (b: BeneficiaryRow) => {
    setIssuing(b.id);
    try {
      const { blob, filename } = await transfersApi.beneficiaryCertificate(b.id);
      saveBlob(blob, filename || `beneficiary-certificate-${b.certificate_no}.pdf`);
    } catch (e) {
      toast.error(ar ? "تعذّر إصدار الشهادة" : "The certificate could not be issued", {
        description: errorText(e, ar ? "حاول مرة أخرى." : "Please try again."),
      });
      // what is missing is on the record: open it so it can be completed
      if ((e as { status?: number }).status === 400 && !b.locked) openEdit(b);
    } finally {
      setIssuing(null);
    }
  };

  // ── delete ──────────────────────────────────────────────────────────────────
  const [deleting, setDeleting] = useState<BeneficiaryRow | null>(null);
  const [removing, setRemoving] = useState(false);
  const remove = async () => {
    if (!deleting) return;
    setRemoving(true);
    try {
      await transfersApi.removeBeneficiary(deleting.id);
      setDeleting(null);
      await refetch();
      toast.success(ar ? "تم حذف المستفيد" : "Beneficiary removed", {
        description: ar ? "لم تعد شهادته صالحة." : "Their certificate is no longer valid.",
      });
    } catch (e) {
      toast.error(ar ? "تعذّر حذف المستفيد" : "Could not remove beneficiary", { description: errorText(e, "") });
    } finally {
      setRemoving(false);
    }
  };

  const initials = (name: string) =>
    name
      .split(" ")
      .filter(Boolean)
      .map((n) => n[0])
      .slice(0, 2)
      .join("");

  return (
    <>
      <Dialog open={open} onOpenChange={onOpenChange}>
        <DialogContent className="max-w-4xl max-h-[92vh] overflow-y-auto" dir={dir}>
          <DialogHeader className="text-start sm:text-start pr-8">
            <div className="inline-flex w-fit items-center gap-2 px-3 py-1 rounded-full bg-primary/10 text-primary text-xs font-semibold">
              <Shield size={12} /> {ar ? "الميراث والمستفيدون" : "Inheritance & Beneficiary"}
            </div>
            <DialogTitle className="text-xl md:text-2xl">
              {ar ? "التركة والورثة والممثلون المفوَّضون" : "Estate, Heirs & Authorized Representatives"}
            </DialogTitle>
            <DialogDescription>
              {ar
                ? "سمِّ الأشخاص الذين يجب أن يستلموا ممتلكاتك، واحتفظ بنسخة من وثيقة هوية كل منهم مع سجله، وحمّل شهادة لكل واحد منهم."
                : "Name the people who should receive your holdings, keep a copy of their identity document with their record, and download a certificate for each of them."}
            </DialogDescription>
          </DialogHeader>

          <section className="space-y-4">
            <div className="flex justify-end">
              <Button size="lg" className="gap-2 w-full sm:w-auto" onClick={openAdd} disabled={locked || loading}>
                <UserPlus size={18} /> {ar ? "إضافة مستفيد" : "Add Beneficiary"}
              </Button>
            </div>

            {locked && (
              <div className="flex items-start gap-2 rounded-lg border border-border bg-muted/50 p-3 text-sm text-muted-foreground">
                <Lock size={16} className="mt-0.5 shrink-0" />
                <span>
                  {ar
                    ? "هذا السجل مغلق: سُجّل حدث نقل لهذا الحساب، ولم يعد من الممكن تغييره. ما زال بالإمكان تحميل الشهادات."
                    : "This register is closed: a transfer event was recorded for this account. It can no longer be changed. Certificates can still be downloaded."}
                </span>
              </div>
            )}

            {/* Allocation overview */}
            <Card>
              <CardContent className="p-5">
                <div className="flex items-center justify-between gap-3 mb-2">
                  <div>
                    <div className="text-xs text-muted-foreground">{ar ? "إجمالي توزيع التركة" : "Total estate allocation"}</div>
                    <div className="text-2xl font-bold text-foreground">
                      {totalAllocated}
                      <span className="text-sm font-normal text-muted-foreground">{ar ? "% من 100%" : "% of 100%"}</span>
                    </div>
                  </div>
                  <Badge variant={totalAllocated === 100 ? "default" : "secondary"} className="gap-1 shrink-0">
                    {totalAllocated === 100 ? <CheckCircle2 size={12} /> : <AlertCircle size={12} />}
                    {totalAllocated === 100
                      ? ar
                        ? "موزّعة بالكامل"
                        : "Fully allocated"
                      : ar
                        ? `${100 - totalAllocated}% غير موزّعة`
                        : `${100 - totalAllocated}% unallocated`}
                  </Badge>
                </div>
                <Progress value={totalAllocated} />
              </CardContent>
            </Card>

            {loading ? (
              <div className="flex justify-center py-8">
                <Loader2 className="w-6 h-6 animate-spin text-muted-foreground" />
              </div>
            ) : (
              <div className="grid md:grid-cols-2 gap-4">
                {beneficiaries.map((b) => {
                  const TIcon = TRIGGERS[b.trigger]?.icon ?? Shield;
                  const role = ROLES[b.role] ?? ROLES.beneficiary;
                  return (
                    <Card key={b.id} className="relative overflow-hidden" data-testid={`beneficiary-${b.id}`}>
                      <div className="absolute top-0 end-0 w-32 h-32 rounded-full bg-primary/5 blur-2xl pointer-events-none" />
                      <CardContent className="p-5 space-y-3 text-sm">
                        <div className="flex items-start justify-between gap-2">
                          <div className="flex items-center gap-3 min-w-0">
                            <div className="w-11 h-11 shrink-0 rounded-full bg-gradient-to-br from-primary to-primary/60 text-primary-foreground flex items-center justify-center font-semibold">
                              {initials(b.full_name)}
                            </div>
                            <div className="min-w-0">
                              <div className="font-semibold text-foreground truncate">{b.full_name}</div>
                              <div className="text-xs text-muted-foreground truncate">{b.relationship}</div>
                            </div>
                          </div>
                          <Badge className={cn("border-0 shrink-0", role.tone)}>{t(role.label)}</Badge>
                        </div>

                        <div>
                          <div className="flex justify-between text-xs text-muted-foreground mb-1">
                            <span>{ar ? "النصيب" : "Allocation"}</span>
                            <span className="font-semibold text-foreground">{b.percent}%</span>
                          </div>
                          <Progress value={b.percent} />
                        </div>

                        <div className="flex flex-wrap gap-1.5">
                          {b.scope.map((s) => (
                            <Badge key={s} variant="secondary" className="text-[10px]">
                              {SCOPES[s] ? t(SCOPES[s]) : s}
                            </Badge>
                          ))}
                        </div>

                        <div className="flex items-center gap-2 text-xs text-muted-foreground">
                          <TIcon size={13} className="text-primary shrink-0" />
                          <span>{TRIGGERS[b.trigger] ? t(TRIGGERS[b.trigger].label) : b.trigger}</span>
                        </div>

                        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
                          <span className="flex items-center gap-1.5">
                            <IdCard size={13} className={b.documents.length ? "text-primary" : ""} />
                            {b.documents.length
                              ? ar
                                ? `نسخة الهوية محفوظة (${b.documents.length})`
                                : `ID copy on file (${b.documents.length})`
                              : ar
                                ? "لا توجد نسخة هوية"
                                : "No ID copy on file"}
                          </span>
                          {b.certificate_no && (
                            <span className="flex items-center gap-1.5" dir="ltr">
                              <ScrollText size={13} className="text-primary" />
                              {b.certificate_no} · v{b.version}
                            </span>
                          )}
                        </div>

                        {b.notes && (
                          <p className="text-xs text-muted-foreground italic border-s-2 border-border ps-2 break-words">"{b.notes}"</p>
                        )}

                        <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-border">
                          <Badge variant={b.status === "active" ? "default" : "secondary"} className="text-[10px]">
                            {b.status === "active"
                              ? ar
                                ? "لديه حساب موثّق"
                                : "Has a verified account"
                              : ar
                                ? "لا يوجد حساب موثّق بعد"
                                : "No verified account yet"}
                          </Badge>
                          <div className="flex items-center gap-1">
                            <Button
                              size="sm"
                              variant="outline"
                              className="gap-1.5"
                              disabled={issuing === b.id}
                              onClick={() => downloadCertificate(b)}
                            >
                              <Download size={14} />
                              {issuing === b.id ? (ar ? "جارٍ التجهيز…" : "Preparing…") : ar ? "الشهادة" : "Certificate"}
                            </Button>
                            <Button
                              size="sm"
                              variant="ghost"
                              aria-label={ar ? `تعديل ${b.full_name}` : `Edit ${b.full_name}`}
                              disabled={b.locked}
                              onClick={() => openEdit(b)}
                            >
                              <Pencil size={14} />
                            </Button>
                            <Button
                              size="sm"
                              variant="ghost"
                              className="text-destructive hover:text-destructive"
                              aria-label={ar ? `حذف ${b.full_name}` : `Remove ${b.full_name}`}
                              disabled={b.locked}
                              onClick={() => setDeleting(b)}
                            >
                              <Trash2 size={14} />
                            </Button>
                          </div>
                        </div>
                      </CardContent>
                    </Card>
                  );
                })}
              </div>
            )}

            {/* What the certificate is for */}
            <Card className="bg-gradient-to-br from-primary/5 to-accent/10 border-primary/20">
              <CardContent className="p-5 flex flex-col sm:flex-row sm:items-center gap-4">
                <div className="w-10 h-10 rounded-full bg-primary/15 text-primary flex items-center justify-center shrink-0">
                  <ScrollText size={18} />
                </div>
                <div className="flex-1">
                  <div className="text-sm font-semibold">{ar ? "كيف تُقدَّم المطالبة" : "How a claim is made"}</div>
                  <div className="text-xs text-muted-foreground mt-0.5">
                    {ar
                      ? "أعطِ كل شخص شهادته. وعند الحاجة يقدّمها مع وثيقة هويته في صفحة المطالبة؛ وبعد تحقق فريقنا يُنقل نصيبه إلى حسابه الخاص. لا يُمنح أحد الدخول إلى حسابك."
                      : "Give each person their certificate. When the time comes, they present it with their own identity document on the claim page; after our team verifies it, their share is transferred to their own account. Nobody is given access to yours."}
                  </div>
                </div>
                <Button asChild variant="outline" size="sm" className="gap-1.5 shrink-0">
                  <Link to="/inheritance-claim" target="_blank" rel="noopener">
                    {ar ? "صفحة المطالبة" : "The claim page"} <ExternalLink size={13} />
                  </Link>
                </Button>
              </CardContent>
            </Card>
          </section>
        </DialogContent>
      </Dialog>

      {/* Add / edit one person */}
      <Dialog open={formOpen} onOpenChange={(o) => (o ? setFormOpen(true) : closeForm())}>
        <DialogContent className="max-w-2xl max-h-[90vh] overflow-y-auto" dir={dir}>
          <DialogHeader className="text-start sm:text-start pr-8">
            <DialogTitle>
              {editing
                ? ar
                  ? `تعديل ${editing.full_name}`
                  : `Edit ${editing.full_name}`
                : ar
                  ? "تعيين مستفيد / وريث"
                  : "Designate Beneficiary / Heir"}
            </DialogTitle>
            <DialogDescription>
              {ar
                ? "بيانات الشخص كما في وثيقة هويته. تُطبع على الشهادة التي تحمّلها له."
                : "The person's details as on their identity document. They are printed on the certificate you download for them."}
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-4">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <div className="space-y-1.5">
                <Label htmlFor="ben-name">{ar ? "الاسم القانوني الكامل" : "Full legal name"}</Label>
                <Input
                  id="ben-name"
                  value={form.full_name}
                  onChange={(e) => setForm({ ...form, full_name: e.target.value })}
                  placeholder={ar ? "كما في الهوية، بالحروف اللاتينية" : "As shown on ID, in Latin letters"}
                />
                <p className="text-[11px] text-muted-foreground">
                  {ar
                    ? "بالحروف اللاتينية كما في جواز سفره: الشهادة تكتب الاسم بهذا الشكل."
                    : "In Latin letters, as in their passport: the certificate states the name that way."}
                </p>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="ben-relationship">{ar ? "صلة القرابة" : "Relationship"}</Label>
                <Input
                  id="ben-relationship"
                  value={form.relationship}
                  onChange={(e) => setForm({ ...form, relationship: e.target.value })}
                  placeholder={ar ? "زوج، ابن، ابنة…" : "Spouse, Son, Daughter…"}
                />
              </div>
              <div className="space-y-1.5">
                <Label>{ar ? "الصفة" : "Role"}</Label>
                <Select value={form.role} onValueChange={(v) => setForm({ ...form, role: v as BeneficiaryRole })} dir={dir}>
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {(Object.keys(ROLES) as BeneficiaryRole[]).map((r) => (
                      <SelectItem key={r} value={r}>
                        {t(ROLES[r].label)}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="ben-email">{ar ? "البريد الإلكتروني" : "Email"}</Label>
                <Input id="ben-email" type="email" dir="ltr" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="ben-phone">{ar ? "الهاتف" : "Phone"}</Label>
                <Input id="ben-phone" type="tel" dir="ltr" value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} />
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div className="space-y-1.5">
                  <Label>{ar ? "نوع الهوية" : "ID type"}</Label>
                  <Select value={form.id_type} onValueChange={(v) => setForm({ ...form, id_type: v })} dir={dir}>
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {Object.entries(ID_TYPES).map(([v, l]) => (
                        <SelectItem key={v} value={v}>
                          {t(l)}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="ben-id-number">{ar ? "رقم الهوية" : "ID number"}</Label>
                  <Input id="ben-id-number" dir="ltr" value={form.id_number} onChange={(e) => setForm({ ...form, id_number: e.target.value })} />
                </div>
              </div>
            </div>

            {/* A copy of the person's identity document, kept with the record */}
            <div className="space-y-2 rounded-lg border border-border p-3">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <Label htmlFor="ben-id-files" className="flex items-center gap-1.5">
                    <IdCard size={15} className="text-primary" /> {ar ? "نسخة من وثيقة هويته" : "Copy of their identity document"}
                  </Label>
                  <p className="text-[11px] text-muted-foreground mt-1">
                    {ar
                      ? "صورة أو PDF لجواز السفر أو بطاقة الهوية (الوجهين إن كان لها وجهان)، حتى 10 ميجابايت لكل ملف. عندما يطالب هذا الشخص، تُقارن وثيقته بهذه النسخة."
                      : "A photo or PDF of the passport or ID card (both sides if it has two), up to 10 MB each. When this person claims, their document is checked against this copy."}
                  </p>
                </div>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="gap-1.5 shrink-0"
                  disabled={savedDocs.length + queued.length >= MAX_ID_FILES}
                  onClick={() => fileInput.current?.click()}
                >
                  <Upload size={14} /> {ar ? "اختر ملفًا" : "Choose file"}
                </Button>
              </div>
              <input
                ref={fileInput}
                id="ben-id-files"
                type="file"
                multiple
                accept={ID_ACCEPT}
                className="sr-only"
                data-testid="id-file-input"
                onChange={(e) => chooseFiles(e.target.files)}
              />
              {savedDocs.length === 0 && queued.length === 0 ? (
                <p className="text-xs text-muted-foreground">{ar ? "لا توجد نسخة محفوظة بعد." : "No copy on file yet."}</p>
              ) : (
                <ul className="space-y-1.5">
                  {savedDocs.map((d) => (
                    <li key={d.id} className="flex items-center justify-between gap-2 rounded-md bg-muted/50 px-2.5 py-1.5 text-xs">
                      <span className="flex items-center gap-1.5 min-w-0">
                        <FileText size={13} className="shrink-0 text-primary" />
                        <span className="truncate" dir="ltr">
                          {d.filename}
                        </span>
                      </span>
                      <span className="flex items-center gap-1 shrink-0">
                        <Button
                          type="button"
                          size="sm"
                          variant="ghost"
                          className="h-7 px-2"
                          aria-label={ar ? `عرض ${d.filename}` : `View ${d.filename}`}
                          onClick={() => editing && viewDocument(editing.id, d)}
                        >
                          <Eye size={13} />
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant="ghost"
                          className="h-7 px-2 text-destructive hover:text-destructive"
                          aria-label={ar ? `حذف ${d.filename}` : `Remove ${d.filename}`}
                          disabled={removingDoc === d.id}
                          onClick={() => editing && removeDocument(editing.id, d.id)}
                        >
                          <Trash2 size={13} />
                        </Button>
                      </span>
                    </li>
                  ))}
                  {queued.map((f, i) => (
                    <li
                      key={`${f.name}-${i}`}
                      className="flex items-center justify-between gap-2 rounded-md border border-dashed border-border px-2.5 py-1.5 text-xs"
                    >
                      <span className="flex items-center gap-1.5 min-w-0">
                        <Upload size={13} className="shrink-0 text-muted-foreground" />
                        <span className="truncate" dir="ltr">
                          {f.name}
                        </span>
                        <span className="text-muted-foreground shrink-0">· {ar ? "يُرفع عند الحفظ" : "uploaded when you save"}</span>
                      </span>
                      <Button
                        type="button"
                        size="sm"
                        variant="ghost"
                        className="h-7 px-2"
                        aria-label={ar ? `عدم رفع ${f.name}` : `Do not upload ${f.name}`}
                        onClick={() => setQueued((q) => q.filter((_, j) => j !== i))}
                      >
                        <X size={13} />
                      </Button>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <Label>{ar ? "نسبة النصيب" : "Allocation percentage"}</Label>
                <span className="text-sm font-semibold text-primary">{form.percent}%</span>
              </div>
              <Slider
                value={[form.percent]}
                onValueChange={(v) => setForm({ ...form, percent: v[0] })}
                min={0}
                max={Math.max(0, 100 - othersAllocated)}
                step={5}
                dir={dir}
              />
              <div className="text-[11px] text-muted-foreground">
                {ar
                  ? `${othersAllocated}% موزّعة على الآخرين · ${Math.max(0, 100 - othersAllocated)}% متاحة لهذا الشخص`
                  : `${othersAllocated}% allocated to others · ${Math.max(0, 100 - othersAllocated)}% available for this person`}
              </div>
            </div>

            <div className="space-y-2">
              <Label>{ar ? "ما يشمله" : "Coverage scope"}</Label>
              <div className="grid grid-cols-2 gap-2">
                {(Object.keys(SCOPES) as BeneficiaryScope[]).map((s) => {
                  const active = form.scope.includes(s);
                  return (
                    <button
                      type="button"
                      key={s}
                      onClick={() => toggleScope(s)}
                      aria-pressed={active}
                      className={cn(
                        "rounded-lg border p-2.5 text-start text-xs font-medium transition-colors",
                        active
                          ? "border-primary bg-primary/5 text-foreground"
                          : "border-border bg-background text-muted-foreground hover:border-primary/40",
                      )}
                    >
                      {t(SCOPES[s])}
                    </button>
                  );
                })}
              </div>
              <p className="text-[11px] text-muted-foreground">
                {ar
                  ? "نصيبه من وحداتك جزء منه دائمًا، وتذهب معه العوائد المستقبلية لتلك الوحدات. اختر رصيد المحفظة أو المحفظة الاستثمارية كاملة لإضافة النسبة نفسها من رصيد محفظتك يوم النقل."
                  : "Their share of your units is always part of it, and the future returns of those units go with them. Tick Wallet Balance or Full Portfolio to add the same share of your wallet balance on the day of the transfer."}
              </p>
            </div>

            <div className="space-y-1.5">
              <Label>{ar ? "شرط النقل" : "Transfer condition"}</Label>
              <Select value={form.trigger} onValueChange={(v) => setForm({ ...form, trigger: v as BeneficiaryTrigger })} dir={dir}>
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {(Object.keys(TRIGGERS) as BeneficiaryTrigger[]).map((k) => (
                    <SelectItem key={k} value={k}>
                      {t(TRIGGERS[k].label)}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <p className="text-[11px] text-muted-foreground">
                {ar
                  ? "هذا يسجّل رغبتك. لا يُنقل شيء تلقائيًا: يتم النقل فقط عبر مطالبة يرسلها هذا الشخص ويراجعها فريقنا."
                  : "This records your wish. Nothing is transferred by itself: a transfer is made only through a claim that this person sends and our team reviews."}
              </p>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="ben-notes">{ar ? "ملاحظات / تعليمات" : "Notes / instructions"}</Label>
              <Textarea
                id="ben-notes"
                value={form.notes}
                onChange={(e) => setForm({ ...form, notes: e.target.value })}
                placeholder={ar ? "رغبات أو شروط أو تعليمات خاصة بهذا المستفيد…" : "Specific wishes, conditions or instructions for this beneficiary…"}
                rows={3}
              />
            </div>

            <div className="flex items-start gap-2 rounded-lg border border-amber-500/30 bg-amber-500/5 p-3 text-xs text-amber-700 dark:text-amber-400">
              <AlertCircle size={14} className="mt-0.5 shrink-0" />
              <span>
                {ar
                  ? "كل تغيير يُسجَّل بتاريخه ويُنشئ إصدارًا جديدًا من شهادة هذا الشخص. التعيين يسجّل رغباتك وليس وصية. لا يتم النقل إلا بعد أن تتحقق Capimax BRX من مطالبة، ويخضع للقانون المعمول به."
                  : "Every change is recorded with its date and makes a new version of this person's certificate. A designation records your wishes; it is not a will. A transfer is made only after Capimax BRX verifies a claim, and is subject to applicable law."}
              </span>
            </div>
          </div>
          <DialogFooter className="gap-2 sm:gap-0">
            <Button variant="outline" onClick={closeForm}>
              {ar ? "إلغاء" : "Cancel"}
            </Button>
            <Button onClick={submit} disabled={saving}>
              {saving ? (ar ? "جارٍ الحفظ…" : "Saving…") : editing ? (ar ? "حفظ التغييرات" : "Save Changes") : ar ? "حفظ المستفيد" : "Save Beneficiary"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <AlertDialog open={deleting !== null} onOpenChange={(o) => !o && setDeleting(null)}>
        <AlertDialogContent dir={dir}>
          <AlertDialogHeader className="text-start sm:text-start">
            <AlertDialogTitle>{ar ? `حذف ${deleting?.full_name}؟` : `Remove ${deleting?.full_name}?`}</AlertDialogTitle>
            <AlertDialogDescription>
              {ar
                ? "يُحذف سجله ونسخ وثيقة هويته، ولا تعود الشهادة التي حمّلتها له صالحة. لا يمكن التراجع عن ذلك."
                : "Their record and the copies of their identity document are deleted, and the certificate you downloaded for them is no longer valid. This cannot be undone."}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter className="gap-2 sm:gap-0">
            <AlertDialogCancel>{ar ? "إبقاء" : "Keep"}</AlertDialogCancel>
            <AlertDialogAction
              className="bg-destructive text-destructive-foreground hover:bg-destructive/90"
              disabled={removing}
              onClick={(e) => {
                e.preventDefault(); // stay open until the server answers
                remove();
              }}
            >
              {ar ? "حذف" : "Remove"}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}

export default BeneficiariesDialog;
