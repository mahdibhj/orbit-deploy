"use client";

import { useState } from "react";
import { Check, Copy, Eye, EyeOff } from "lucide-react";
import { cn } from "./cn";

export function useCopy() {
  const [copied, setCopied] = useState(false);
  const copy = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const area = document.createElement("textarea");
      area.value = text;
      document.body.appendChild(area);
      area.select();
      document.execCommand("copy");
      area.remove();
    }
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };
  return { copied, copy };
}

export function CopyButton({ text, className, label }: { text: string; className?: string; label?: string }) {
  const { copied, copy } = useCopy();
  return (
    <button
      type="button"
      onClick={() => copy(text)}
      className={cn("inline-flex items-center gap-1.5 rounded-md px-1.5 py-1 text-xs text-muted-foreground transition-colors hover:bg-muted hover:text-foreground", className)}
      aria-label="Copy"
    >
      {copied ? <Check className="h-3.5 w-3.5 text-success" /> : <Copy className="h-3.5 w-3.5" />}
      {label && <span>{copied ? "Copied" : label}</span>}
    </button>
  );
}

/** A value to copy: an IP, a webhook URL, a command. Secrets are masked until asked. */
export function CopyField({ value, secret, className, mono = true }: { value: string; secret?: boolean; className?: string; mono?: boolean }) {
  const [shown, setShown] = useState(!secret);
  return (
    <div className={cn("flex min-w-0 items-center gap-1 rounded-lg border border-border bg-subtle py-1 pr-1 pl-3", className)}>
      <span className={cn("min-w-0 flex-1 truncate text-sm", mono && "font-mono text-[13px]")}>{shown ? value : "•".repeat(Math.min(28, value.length || 12))}</span>
      {secret && (
        <button type="button" onClick={() => setShown(!shown)} className="rounded-md p-1 text-muted-foreground hover:bg-muted hover:text-foreground" aria-label={shown ? "Hide" : "Show"}>
          {shown ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
        </button>
      )}
      <CopyButton text={value} />
    </div>
  );
}

export function CodeBlock({ code, title, className, maxHeight = "28rem" }: { code: string; title?: string; className?: string; maxHeight?: string }) {
  return (
    <div className={cn("terminal overflow-hidden rounded-xl border border-white/10", className)}>
      <div className="flex items-center justify-between border-b border-white/10 px-3 py-1.5">
        <span className="font-mono text-xs text-white/50">{title ?? "shell"}</span>
        <CopyButton text={code} label="Copy" className="text-white/60 hover:bg-white/10 hover:text-white" />
      </div>
      <pre className="overflow-auto p-4 font-mono text-[12.5px] leading-relaxed" style={{ maxHeight }}>
        <code>{code}</code>
      </pre>
    </div>
  );
}
