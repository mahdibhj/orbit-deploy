"use client";

import { CheckCircle2, Info, X, XCircle } from "lucide-react";
import { useToasts } from "@/lib/toast";

export function Toaster() {
  const { toasts, dismiss } = useToasts();
  return (
    <div className="pointer-events-none fixed right-4 bottom-4 z-[60] flex w-[min(92vw,380px)] flex-col gap-2">
      {toasts.map((t) => (
        <div key={t.id} className="pointer-events-auto flex items-start gap-3 rounded-xl border border-border bg-elevated px-4 py-3 shadow-pop animate-rise">
          <div className="mt-0.5">
            {t.tone === "success" ? <CheckCircle2 className="h-4 w-4 text-success" /> : t.tone === "error" ? <XCircle className="h-4 w-4 text-danger" /> : <Info className="h-4 w-4 text-info" />}
          </div>
          <div className="min-w-0 flex-1 text-sm">
            <div className="font-medium">{t.title}</div>
            {t.description && <div className="mt-0.5 text-muted-foreground">{t.description}</div>}
          </div>
          <button onClick={() => dismiss(t.id)} className="text-muted-foreground hover:text-foreground" aria-label="Dismiss">
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      ))}
    </div>
  );
}
