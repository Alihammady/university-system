"use client";

import { useTranslations } from "next-intl";
import type { ButtonHTMLAttributes, InputHTMLAttributes, ReactNode, SelectHTMLAttributes, TextareaHTMLAttributes } from "react";
import { ApiError } from "@/lib/api";
import { BannerObject } from "./css3d";
import { Scene3D } from "./scene3d";
import type { SceneKind } from "./three/scenes";

const cx = (...names: (string | false | null | undefined)[]) => names.filter(Boolean).join(" ");

export function Button({
  variant = "primary",
  className,
  busy,
  children,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" | "danger" | "ghost"; busy?: boolean }) {
  const styles = {
    primary: "bg-brand-600 text-white shadow-sm hover:bg-brand-700 active:bg-brand-800",
    secondary: "border border-slate-200 bg-white text-slate-700 shadow-sm hover:border-slate-300 hover:bg-slate-50 hover:text-slate-900",
    danger: "bg-red-600 text-white shadow-sm hover:bg-red-700",
    ghost: "text-brand-700 hover:bg-brand-50",
  }[variant];
  return (
    <button
      {...props}
      disabled={props.disabled || busy}
      className={cx(
        "ui-button inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-lg px-3.5 py-2 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-50",
        styles,
        className,
      )}
    >
      {busy && <span className="h-3 w-3 animate-spin rounded-full border-2 border-current border-e-transparent" aria-hidden />}
      {children}
    </button>
  );
}

export function Card({ title, actions, children, className }: { title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={cx("rounded-xl border border-slate-200/80 bg-white shadow-card", className)}>
      {(title || actions) && (
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-5 py-3.5">
          {title && <h2 className="text-[15px] font-semibold tracking-tight text-slate-900">{title}</h2>}
          {actions}
        </header>
      )}
      <div className="p-5">{children}</div>
    </section>
  );
}

function DashboardArtwork() {
  return (
    <svg className="dashboard-art" viewBox="0 0 300 170" fill="none" aria-hidden focusable="false">
      <g stroke="currentColor" strokeWidth="1.2">
        {Array.from({ length: 9 }, (_, i) => (
          <path key={i} d={`M ${38 + i * 9} 170 Q ${12 + i * 9} 88 ${122 + i * 9} 30 Q ${198 + i * 8} -9 300 ${24 + i * 9}`} />
        ))}
        <path d="M120 128 190 91l70 36-70 37zM120 116l70-37 70 36M120 104l70-37 70 36M120 92l70-37 70 36" />
      </g>
      <circle cx="191" cy="54" r="4" fill="currentColor" />
    </svg>
  );
}

export function PageHeader({
  title,
  subtitle,
  actions,
  dashboard = false,
  scene,
}: {
  title: ReactNode;
  subtitle?: ReactNode;
  actions?: ReactNode;
  dashboard?: boolean;
  /** Dashboard only: an interactive 3D object in the banner (WebGL, or CSS 3D without a GPU). */
  scene?: Exclude<SceneKind, "login">;
}) {
  return (
    <div className={cx("page-heading mb-6 flex flex-wrap items-end justify-between gap-4", dashboard && "dashboard-heading")}>
      {dashboard &&
        (scene ? (
          <Scene3D kind={scene} track=".dashboard-heading" className="dashboard-scene">
            <BannerObject kind={scene} />
          </Scene3D>
        ) : (
          <DashboardArtwork />
        ))}
      <div className="relative min-w-0">
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900 sm:text-[1.7rem]">{title}</h1>
        {subtitle && <p className="mt-1.5 max-w-3xl text-sm leading-6 text-slate-500">{subtitle}</p>}
      </div>
      {actions && <div className="dashboard-actions relative flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

const tones = {
  gray: "bg-slate-50 text-slate-700 ring-slate-200",
  green: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  amber: "bg-amber-50 text-amber-800 ring-amber-200",
  red: "bg-red-50 text-red-700 ring-red-200",
  blue: "bg-brand-50 text-brand-700 ring-brand-200",
};
export type Tone = keyof typeof tones;

export function Badge({ tone = "gray", children }: { tone?: Tone; children: ReactNode }) {
  return <span className={cx("inline-flex items-center gap-1 whitespace-nowrap rounded-md px-2 py-0.5 text-xs font-medium ring-1 ring-inset", tones[tone])}>{children}</span>;
}

export function Stat({ label, value, hint, tone }: { label: ReactNode; value: ReactNode; hint?: ReactNode; tone?: Tone }) {
  return (
    <div className="stat-card relative overflow-hidden rounded-xl border border-slate-200/80 bg-white p-5 shadow-card">
      <span aria-hidden className={cx("stat-symbol", tone === "red" ? "stat-red" : tone === "amber" ? "stat-amber" : tone === "green" ? "stat-green" : "")}>
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" aria-hidden>
          <path d="M5 18V13M12 18V8M19 18V5" />
        </svg>
      </span>
      <div className="stat-label text-xs font-medium text-slate-500">{label}</div>
      <div className={cx("mt-2 text-[1.75rem] font-semibold leading-none tracking-tight tabular-nums", tone === "red" ? "text-red-700" : "text-slate-900")}>{value}</div>
      {hint && <div className="mt-2 text-xs text-slate-500">{hint}</div>}
    </div>
  );
}

export function Table({ head, children, empty }: { head: ReactNode[]; children: ReactNode; empty?: boolean }) {
  const t = useTranslations("common");
  return (
    <div className="data-table scroll-thin overflow-x-auto rounded-lg border border-slate-100">
      <table className="w-full text-start text-sm">
        <thead>
          <tr className="border-b border-slate-100 bg-slate-50/80 text-slate-500">
            {head.map((cell, index) => (
              <th key={index} className="whitespace-nowrap px-4 py-2.5 text-start text-xs font-semibold uppercase tracking-wide">
                {cell}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100 [&>tr:hover]:bg-slate-50/70">{children}</tbody>
      </table>
      {empty && <p className="px-4 py-10 text-center text-sm text-slate-500">{t("empty")}</p>}
    </div>
  );
}

export const Td = ({ children, className }: { children?: ReactNode; className?: string }) => (
  <td className={cx("px-4 py-3 align-middle text-slate-700", className)}>{children}</td>
);

export function Field({ label, children, hint }: { label: ReactNode; children: ReactNode; hint?: ReactNode }) {
  return (
    <label className="block text-sm">
      <span className="mb-1.5 block font-medium text-slate-700">{label}</span>
      {children}
      {hint && <span className="mt-1.5 block text-xs leading-5 text-slate-500">{hint}</span>}
    </label>
  );
}

const control =
  "w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 shadow-sm transition placeholder:text-slate-400 hover:border-slate-400 focus:border-brand-500 focus:outline-none focus:ring-4 focus:ring-brand-500/15 disabled:bg-slate-50 disabled:text-slate-500";
export const Input = (props: InputHTMLAttributes<HTMLInputElement>) => <input {...props} className={cx(control, props.className)} />;
export const Select = (props: SelectHTMLAttributes<HTMLSelectElement>) => <select {...props} className={cx(control, props.className)} />;
export const Textarea = (props: TextareaHTMLAttributes<HTMLTextAreaElement>) => <textarea {...props} className={cx(control, props.className)} />;

export function ErrorBox({ error }: { error: unknown }) {
  const t = useTranslations("common");
  if (!error) return null;
  const problem = error instanceof ApiError ? error.problem : null;
  return (
    <div role="alert" className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
      <div className="font-medium">{problem?.title ?? t("error")}</div>
      {problem?.detail && problem.detail !== problem.title && <div className="mt-0.5">{problem.detail}</div>}
      {problem?.errors?.map((item) => (
        <div key={item.field + item.code} className="mt-0.5 text-xs">
          {item.field}: {item.message}
        </div>
      ))}
    </div>
  );
}

export function Notice({ tone = "green", children }: { tone?: "green" | "amber" | "blue"; children: ReactNode }) {
  const styles = {
    green: "border-emerald-200 bg-emerald-50 text-emerald-800",
    amber: "border-amber-200 bg-amber-50 text-amber-900",
    blue: "border-brand-100 bg-brand-50 text-brand-900",
  }[tone];
  return <div role="status" className={cx("rounded-lg border px-4 py-3 text-sm leading-6", styles)}>{children}</div>;
}

export function Loading() {
  const t = useTranslations("common");
  return (
    <div className="flex items-center justify-center gap-3 py-12 text-sm text-slate-500" role="status">
      <span className="h-5 w-5 animate-spin rounded-full border-2 border-brand-200 border-t-brand-600" aria-hidden />
      {t("loading")}
    </div>
  );
}

export function Query<T>({ query, children }: { query: { data?: T; error: unknown; isLoading: boolean }; children: (data: T) => ReactNode }) {
  if (query.isLoading) return <Loading />;
  if (query.error) return <ErrorBox error={query.error} />;
  if (query.data === undefined) return null;
  return <>{children(query.data)}</>;
}

export function Modal({ title, open, onClose, children }: { title: ReactNode; open: boolean; onClose: () => void; children: ReactNode }) {
  const t = useTranslations("common");
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/50 p-4 backdrop-blur-[2px]" role="dialog" aria-modal>
      <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-2xl bg-white shadow-lift ring-1 ring-slate-900/5">
        <div className="sticky top-0 z-10 flex items-center justify-between gap-3 border-b border-slate-100 bg-white/95 px-6 py-4 backdrop-blur">
          <h2 className="text-base font-semibold tracking-tight text-slate-900">{title}</h2>
          <button onClick={onClose} className="rounded-md px-2 py-1 text-sm font-medium text-slate-500 hover:bg-slate-100 hover:text-slate-800">
            {t("close")}
          </button>
        </div>
        <div className="p-6">{children}</div>
      </div>
    </div>
  );
}

export function Tabs<K extends string>({ tabs, active, onChange }: { tabs: { key: K; label: ReactNode }[]; active: K; onChange: (key: K) => void }) {
  return (
    <div className="workspace-tabs scroll-thin mb-5 flex gap-1 overflow-x-auto border-b border-slate-200" role="tablist">
      {tabs.map((tab) => (
        <button
          key={tab.key}
          role="tab"
          aria-selected={tab.key === active}
          onClick={() => onChange(tab.key)}
          className={cx(
            "-mb-px whitespace-nowrap border-b-2 px-3.5 py-2.5 text-sm font-medium transition-colors",
            tab.key === active ? "border-brand-600 text-brand-700" : "border-transparent text-slate-500 hover:border-slate-300 hover:text-slate-800",
          )}
        >
          {tab.label}
        </button>
      ))}
    </div>
  );
}
