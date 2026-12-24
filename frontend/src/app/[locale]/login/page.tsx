"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useLocale, useTranslations } from "next-intl";
import { useSearchParams } from "next/navigation";
import { Suspense, useState, type FormEvent } from "react";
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
  const locale = useLocale();
  const router = useRouter();
  const params = useSearchParams();
  const client = useQueryClient();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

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

  return (
    <div className="flex min-h-screen items-center justify-center bg-gradient-to-br from-brand-900 to-brand-600 p-4">
      <div className="w-full max-w-md rounded-xl bg-white p-8 shadow-xl">
        <div className="mb-6 flex items-start justify-between gap-2">
          <div>
            <h1 className="text-2xl font-semibold text-slate-900">{t("title")}</h1>
            <p className="mt-1 text-sm text-slate-600">{t("subtitle")}</p>
          </div>
          <Link href="/login" locale={locale === "ar" ? "en" : "ar"} className="text-sm text-brand-700 underline">
            {t("otherLanguage")}
          </Link>
        </div>
        <form onSubmit={submit} className="space-y-4">
          <Field label={t("email")}>
            <Input type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} dir="ltr" />
          </Field>
          <Field label={t("password")}>
            <Input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} dir="ltr" />
          </Field>
          <ErrorBox error={error} />
          <Button type="submit" busy={busy} className="w-full">
            {t("submit")}
          </Button>
        </form>
        <p className="mt-4 text-sm text-slate-600">{tp("forgotPassword")}</p>
        {process.env.NEXT_PUBLIC_DEMO_MODE === "true" && (
          <div className="mt-6 rounded-md border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
            <p className="mb-2 font-medium">{t("demoTitle")}</p>
            <ul className="space-y-1">
              {DEMO_ACCOUNTS.map(([account, role]) => (
                <li key={account}>
                  <button type="button" className="underline" dir="ltr" onClick={() => setEmail(account)}>
                    {account}
                  </button>{" "}
                  — {tr(role)}
                </li>
              ))}
            </ul>
            <p className="mt-2">{t("demoPassword")}</p>
          </div>
        )}
      </div>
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
