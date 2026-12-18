import { ReactNode, ButtonHTMLAttributes, InputHTMLAttributes, SelectHTMLAttributes, useEffect, useState } from "react";
import { Loader2, AlertTriangle, XCircle, Info, CheckCircle2 } from "lucide-react";
import type { Severity } from "../api";

export function cx(...c: (string | false | null | undefined)[]) {
  return c.filter(Boolean).join(" ");
}

type BtnProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "ghost" | "danger";
  size?: "sm" | "md";
  loading?: boolean;
  icon?: ReactNode;
};

export function Button({ variant = "secondary", size = "md", loading, icon, className, children, disabled, ...p }: BtnProps) {
  const base = "inline-flex items-center justify-center gap-1.5 rounded-md font-medium transition-colors disabled:opacity-50 disabled:cursor-not-allowed whitespace-nowrap";
  const sizes = { sm: "h-7 px-2.5 text-xs", md: "h-9 px-3.5 text-sm" };
  const variants = {
    primary: "bg-emerald-600 text-white hover:bg-emerald-500 shadow-sm",
    secondary: "bg-white text-zinc-800 border border-zinc-300 hover:bg-zinc-100 dark:bg-zinc-900 dark:text-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-800",
    ghost: "text-zinc-600 hover:bg-zinc-200/60 dark:text-zinc-300 dark:hover:bg-zinc-800",
    danger: "bg-red-600 text-white hover:bg-red-500",
  };
  return (
    <button className={cx(base, sizes[size], variants[variant], className)} disabled={disabled || loading} {...p}>
      {loading ? <Loader2 className="size-4 animate-spin" /> : icon}
      {children}
    </button>
  );
}

export function Card({ title, actions, children, className, pad = true }: { title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string; pad?: boolean }) {
  return (
    <section className={cx("rounded-xl border border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900", className)}>
      {(title || actions) && (
        <header className="flex items-center justify-between gap-2 border-b border-zinc-200 px-4 py-2.5 dark:border-zinc-800">
          <h3 className="text-sm font-semibold">{title}</h3>
          <div className="flex items-center gap-2">{actions}</div>
        </header>
      )}
      <div className={pad ? "p-4" : ""}>{children}</div>
    </section>
  );
}

export function Input(p: InputHTMLAttributes<HTMLInputElement>) {
  return (
    <input
      {...p}
      className={cx(
        "h-9 w-full rounded-md border border-zinc-300 bg-white px-3 text-sm outline-none placeholder:text-zinc-400 focus:border-emerald-500 focus:ring-2 focus:ring-emerald-500/20 dark:border-zinc-700 dark:bg-zinc-950",
        p.className,
      )}
    />
  );
}

export function Select(p: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select
      {...p}
      className={cx(
        "h-9 rounded-md border border-zinc-300 bg-white px-2 text-sm outline-none focus:border-emerald-500 dark:border-zinc-700 dark:bg-zinc-950",
        p.className,
      )}
    />
  );
}

export function Badge({ children, tone = "zinc", className, title }: { children: ReactNode; tone?: "zinc" | "red" | "amber" | "emerald" | "sky" | "violet"; className?: string; title?: string }) {
  const tones = {
    zinc: "bg-zinc-100 text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300",
    red: "bg-red-100 text-red-700 dark:bg-red-950 dark:text-red-300",
    amber: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300",
    emerald: "bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300",
    sky: "bg-sky-100 text-sky-700 dark:bg-sky-950 dark:text-sky-300",
    violet: "bg-violet-100 text-violet-700 dark:bg-violet-950 dark:text-violet-300",
  };
  return (
    <span title={title} className={cx("inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] font-medium", tones[tone], className)}>
      {children}
    </span>
  );
}

export const sevTone = (s?: Severity | "ok") => (s === "error" ? "red" : s === "warn" ? "amber" : s === "ok" ? "emerald" : s === "info" ? "sky" : "zinc") as any;

export function SevIcon({ s, className = "size-4" }: { s: Severity | "ok"; className?: string }) {
  if (s === "error") return <XCircle className={cx(className, "text-red-500")} />;
  if (s === "warn") return <AlertTriangle className={cx(className, "text-amber-500")} />;
  if (s === "ok") return <CheckCircle2 className={cx(className, "text-emerald-500")} />;
  return <Info className={cx(className, "text-sky-500")} />;
}

export function Spinner({ label }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 p-4 text-sm text-zinc-500">
      <Loader2 className="size-4 animate-spin" /> {label ?? "Loading…"}
    </div>
  );
}

export function ErrorBox({ error }: { error: unknown }) {
  if (!error) return null;
  return (
    <div className="flex items-start gap-2 rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-700 dark:border-red-900 dark:bg-red-950/50 dark:text-red-300">
      <XCircle className="mt-0.5 size-4 shrink-0" />
      <span className="whitespace-pre-wrap break-words">{(error as Error).message ?? String(error)}</span>
    </div>
  );
}

export function ScoreRing({ score, size = 64 }: { score: number; size?: number }) {
  const r = size / 2 - 5;
  const c = 2 * Math.PI * r;
  const color = score >= 90 ? "#10b981" : score >= 70 ? "#f59e0b" : "#ef4444";
  return (
    <svg width={size} height={size} className="shrink-0">
      <circle cx={size / 2} cy={size / 2} r={r} fill="none" strokeWidth="6" className="stroke-zinc-200 dark:stroke-zinc-800" />
      <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={color} strokeWidth="6" strokeLinecap="round"
        strokeDasharray={`${(c * score) / 100} ${c}`} transform={`rotate(-90 ${size / 2} ${size / 2})`} />
      <text x="50%" y="52%" dominantBaseline="middle" textAnchor="middle" className="fill-current text-sm font-bold">{score}</text>
    </svg>
  );
}

export function Stat({ label, value, tone, sub }: { label: string; value: ReactNode; tone?: string; sub?: ReactNode }) {
  return (
    <div className="rounded-xl border border-zinc-200 bg-white p-4 dark:border-zinc-800 dark:bg-zinc-900">
      <div className="text-xs font-medium uppercase tracking-wide text-zinc-500">{label}</div>
      <div className={cx("mt-1 text-2xl font-semibold tabular-nums", tone)}>{value}</div>
      {sub && <div className="mt-0.5 text-xs text-zinc-500">{sub}</div>}
    </div>
  );
}

/** Inline-fetch an SVG and embed it (so it scales and themes). */
export function SvgView({ url, className, empty, method = "GET", body }: { url: string | null; className?: string; empty?: ReactNode; method?: "GET" | "POST"; body?: unknown }) {
  const [svg, setSvg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const key = url + JSON.stringify(body ?? "");
  useEffect(() => {
    let live = true;
    setSvg(null);
    setErr(null);
    if (!url) return;
    fetch(url, method === "POST" ? { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : undefined)
      .then(async (r) => {
        if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
        return r.text();
      })
      .then((t) => live && setSvg(t.replace(/<\?xml[^>]*>/, "").replace(/<!DOCTYPE[^>]*>/, "").replace(/width="[^"]*mm"\s+height="[^"]*mm"/, "")))
      .catch((e) => live && setErr(String(e.message || e)));
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  if (!url) return <div className={cx("grid place-items-center text-sm text-zinc-400", className)}>{empty ?? "—"}</div>;
  if (err) return <div className={cx("grid place-items-center p-3 text-center text-xs text-red-500", className)}>{err}</div>;
  if (!svg) return <div className={cx("grid place-items-center", className)}><Loader2 className="size-5 animate-spin text-zinc-400" /></div>;
  return <div className={cx("kicad-svg overflow-hidden p-2", className)} dangerouslySetInnerHTML={{ __html: svg }} />;
}

export function Empty({ icon, title, children }: { icon?: ReactNode; title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-zinc-300 p-10 text-center dark:border-zinc-700">
      <div className="text-zinc-400">{icon}</div>
      <div className="font-medium">{title}</div>
      <div className="max-w-md text-sm text-zinc-500">{children}</div>
    </div>
  );
}

export function Tabs<T extends string>({ value, onChange, tabs }: { value: T; onChange: (v: T) => void; tabs: { id: T; label: ReactNode }[] }) {
  return (
    <div className="inline-flex shrink-0 rounded-lg bg-zinc-100 p-0.5 dark:bg-zinc-800">
      {tabs.map((t) => (
        <button key={t.id} onClick={() => onChange(t.id)}
          className={cx("whitespace-nowrap rounded-md px-3 py-1 text-xs font-medium transition", value === t.id ? "bg-white shadow-sm dark:bg-zinc-950" : "text-zinc-500 hover:text-zinc-800 dark:hover:text-zinc-200")}>
          {t.label}
        </button>
      ))}
    </div>
  );
}
