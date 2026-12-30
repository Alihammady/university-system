"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useLocale, useTranslations } from "next-intl";
import { useSearchParams } from "next/navigation";
import { Suspense, useState, type FormEvent } from "react";
import { LoginObjects } from "@/components/css3d";
import { Icon, LogoMark } from "@/components/icons";
import { Intro } from "@/components/intro";
import { Scene3D } from "@/components/scene3d";
import { ThemeToggle } from "@/components/theme";
import { Button, ErrorBox, Field, Input } from "@/components/ui";
import { Link, useRouter } from "@/i18n/routing";
import { api } from "@/lib/api";
import { homeFor, useApiLocale } from "@/lib/session";
import type { Me } from "@/lib/types";

// Synthetic demo accounts (seeded by `make seed`; password from SEED_USER_PASSWORD). Shown only
// when NEXT_PUBLIC_DEMO_MODE=true, never in a real deployment.
const DEMO_ACCOUNTS = [
  ["stu_good_standing@example.edu", "student"],
  ["stu_quiz_open@example.edu", "student"],
  ["stu_missing_prereq@example.edu", "student"],
  ["ins_two_sections@example.edu", "instructor"],
  ["dh_cs@example.edu", "dept_head"],
  ["reg_main@example.edu", "registrar"],
  ["adm_general@example.edu", "admin"],
] as const;

function LoginForm() {
  useApiLocale();
  const t = useTranslations("login");
  const tp = useTranslations("platform.login");
  const tr = useTranslations("roles");
  const ti = useTranslations("platform.intro");
  const ta = useTranslations("app");
  const locale = useLocale();
  const router = useRouter();
  const params = useSearchParams();
  const client = useQueryClient();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [introRun, setIntroRun] = useState(0);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const me = await api<Me>("/auth/login", { method: "POST", body: { email, password } });
      client.setQueryData(["me"], me);
      const next = params.get("next");
      const target = next && next.startsWith("/") && !next.startsWith("//") ? next.replace(/^\/(en|ar)(?=\/|$)/, "") || "/" : homeFor(me.primary_role);
      router.replace(target, { locale });
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  const features = ["content", "quizzes", "community", "analytics"] as const;
  return (
    <div className="login-layout grid min-h-screen bg-white lg:grid-cols-[1.05fr_1fr]">
      <Intro key={introRun} replay={introRun > 0} />
      <aside className="login-visual relative hidden overflow-hidden px-12 py-12 text-white lg:flex lg:flex-col lg:justify-between">
        <div aria-hidden className="pointer-events-none absolute -end-24 -top-24 h-96 w-96 rounded-full bg-emerald-400/15 blur-3xl" />
        <div aria-hidden className="pointer-events-none absolute -bottom-32 -start-16 h-96 w-96 rounded-full bg-amber-400/10 blur-3xl" />
        <Scene3D kind="login" track=".login-visual" className="login-scene">
          <LoginObjects />
        </Scene3D>
        <div className="relative flex items-center gap-3">
          <span className="text-white/95"><LogoMark className="h-10 w-10" /></span>
          <span className="text-lg font-semibold tracking-tight">{ta("name")}</span>
        </div>
        <div className="relative max-w-md">
          <h2 className="text-4xl font-semibold leading-tight tracking-tight">{tp("tagline")}</h2>
          <p className="mt-4 text-base leading-7 text-white/85">{tp("intro")}</p>
          <ul className="mt-8 space-y-3">
            {features.map((feature) => (
              <li key={feature} className="flex items-center gap-3 text-sm text-white/90">
                <span className="flex h-7 w-7 items-center justify-center rounded-full bg-white/10 ring-1 ring-white/20">
                  <Icon name="check" className="h-4 w-4" />
                </span>
                {tp(`features.${feature}`)}
              </li>
            ))}
          </ul>
        </div>
        <p className="relative max-w-md text-xs leading-5 text-white/65">{tp("secure")}</p>
      </aside>
      <main className="login-panel flex items-center justify-center px-6 py-12 sm:px-10">
        <div className="w-full max-w-sm">
          <div className="mb-8 flex items-center justify-between gap-3">
            <span className="flex items-center gap-2 text-brand-600 lg:hidden">
              <LogoMark />
              <span className="text-sm font-semibold text-slate-900">{ta("name")}</span>
            </span>
            <ThemeToggle className="ms-auto" />
            <Link
              href="/login"
              locale={locale === "ar" ? "en" : "ar"}
              className=" inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-sm font-medium text-slate-600 hover:bg-slate-100 hover:text-slate-900"
            >
              <Icon name="globe" className="h-4 w-4" />
              {t("otherLanguage")}
            </Link>
          </div>
          <p className="text-sm font-medium text-brand-600">{tp("welcome")}</p>
          <h1 className="mt-1 text-3xl font-semibold tracking-tight text-slate-900">{t("title")}</h1>
          <p className="mt-2 text-sm text-slate-500">{t("subtitle")}</p>
          <form onSubmit={submit} className="mt-8 space-y-5">
            <Field label={t("email")}>
              <Input type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} dir="ltr" className="py-2.5" />
            </Field>
            <Field label={t("password")}>
              <Input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} dir="ltr" className="py-2.5" />
            </Field>
            <ErrorBox error={error} />
            <Button type="submit" busy={busy} className="w-full py-2.5">
              {t("submit")}
            </Button>
          </form>
          <p className="mt-6 text-sm leading-6 text-slate-500">{tp("forgotPassword")}</p>
          <button type="button" onClick={() => setIntroRun((n) => n + 1)} className="mt-3 inline-flex items-center gap-1.5 text-xs font-medium text-slate-500 hover:text-brand-700">
            <Icon name="play" className="h-3.5 w-3.5" />
            {ti("replay")}
          </button>
          {process.env.NEXT_PUBLIC_DEMO_MODE === "true" && (
            <div className="mt-8 rounded-xl border border-amber-200 bg-amber-50/70 p-4 text-xs text-amber-900">
              <p className="mb-2 font-semibold">{t("demoTitle")}</p>
              <ul className="space-y-1.5">
                {DEMO_ACCOUNTS.map(([account, role]) => (
                  <li key={account} className="flex flex-wrap items-center justify-between gap-2">
                    <button type="button" className="font-mono text-[11px] text-amber-950 underline decoration-amber-300 underline-offset-2 hover:decoration-amber-600" dir="ltr" onClick={() => setEmail(account)}>
                      {account}
                    </button>
                    <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-medium">{tr(role)}</span>
                  </li>
                ))}
              </ul>
              <p className="mt-3">{t("demoPassword")}</p>
            </div>
          )}
        </div>
      </main>
    </div>
  );
}

export default function LoginPage() {
  return (
    <Suspense>
      <LoginForm />
    </Suspense>
  );
}
