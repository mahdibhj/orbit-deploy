import Link from "next/link";
import type { ButtonHTMLAttributes, ReactNode } from "react";
import { cn } from "./cn";
import { Spinner } from "./feedback";

const base =
  "inline-flex items-center justify-center gap-2 rounded-lg font-medium transition-all duration-150 select-none " +
  "active:scale-[0.98] disabled:pointer-events-none disabled:opacity-50 whitespace-nowrap";

const variants = {
  primary: "bg-primary text-primary-foreground hover:bg-primary-hover shadow-[0_1px_0_0_hsl(0_0%_100%/0.15)_inset,0_1px_2px_hsl(var(--shadow)/0.2)]",
  secondary: "bg-muted text-foreground hover:bg-muted/70 border border-border",
  outline: "border border-border bg-card text-foreground hover:bg-muted",
  ghost: "text-muted-foreground hover:bg-muted hover:text-foreground",
  danger: "bg-danger text-white hover:bg-danger/90",
  "danger-soft": "bg-danger-soft text-danger hover:bg-danger/20",
} as const;

const sizes = {
  xs: "h-7 px-2 text-xs",
  sm: "h-8 px-3 text-sm",
  md: "h-9 px-4 text-sm",
  lg: "h-11 px-6 text-[15px]",
  icon: "h-8 w-8",
} as const;

export type ButtonVariant = keyof typeof variants;
export type ButtonSize = keyof typeof sizes;

type Common = { variant?: ButtonVariant; size?: ButtonSize; className?: string };

const look = (variant: ButtonVariant, size: ButtonSize, className?: string) => cn(base, variants[variant], sizes[size], className);

export function Button({
  variant = "primary",
  size = "md",
  loading = false,
  className,
  children,
  type = "button",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & Common & { loading?: boolean }) {
  return (
    <button type={type} className={look(variant, size, className)} disabled={props.disabled || loading} {...props}>
      {loading && <Spinner className="h-3.5 w-3.5" />}
      {children}
    </button>
  );
}

/** Same look, but a real link (navigation is a link, an action is a button). */
export function ButtonLink({ href, variant = "primary", size = "md", className, children, external }: Common & { href: string; children: ReactNode; external?: boolean }) {
  if (external) {
    return (
      <a href={href} target="_blank" rel="noreferrer" className={look(variant, size, className)}>
        {children}
      </a>
    );
  }
  return (
    <Link href={href} className={look(variant, size, className)}>
      {children}
    </Link>
  );
}
