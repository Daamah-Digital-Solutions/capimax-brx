import { useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { capi, errorMessage } from "./api";
import { useControl } from "./ControlContext";
import type { Job } from "./types";

/** Start a background job (export, report file, pack…) and point the user to the downloads centre. */
export function useStartJob() {
  const { L } = useControl();
  const qc = useQueryClient();
  const navigate = useNavigate();
  return async (path: string, body: unknown): Promise<Job | null> => {
    try {
      const job = await capi<Job>(path, { body });
      qc.invalidateQueries({ queryKey: ["control", "jobs"] });
      toast.success(L("Your file is being prepared", "جارٍ تجهيز ملفك"), {
        description: `${job.ref} · ${L("It will appear in the downloads centre.", "سيظهر في مركز التنزيلات.")}`,
        action: { label: L("Open downloads", "فتح التنزيلات"), onClick: () => navigate("/control/downloads") },
      });
      return job;
    } catch (e) {
      toast.error(errorMessage(e));
      return null;
    }
  };
}
