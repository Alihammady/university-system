"use client";

// Public: complete a password reset with the single-use link a registrar or administrator issued.
// The token travels in the URL fragment (#token=...), which browsers never send to servers or
// put in Referer headers; it is read here and removed from the address bar.

import { useLocale, useTranslations } from "next-intl";
import { useEffect, useState, type FormEvent } from "react";
import { Button, ErrorBox, Field, Input, Notice } from "@/components/ui";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import { useApiLocale } from "@/lib/session";

const MIN_PASSWORD_LENGTH = 12; // docs/security.md §2

export default function ResetPasswordPage() {
  useApiLocale();
  const t = useTranslations("platform.reset");
  const locale = useLocale();
  const [token, setToken] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [localError, setLocalError] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);

  useEffect(() => {
    const hash = new URLSearchParams(window.location.hash.replace(/^#/, ""));
    const value = hash.get("token");
    if (value) {
      setToken(value);
      window.history.replaceState(null, "", window.location.pathname);
    }
    setReady(true);
  }, []);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    if (password.length < MIN_PASSWORD_LENGTH) return setLocalError(t("tooShort", { min: MIN_PASSWORD_LENGTH }));
    if (password !== confirm) return setLocalError(t("mismatch"));
    setLocalError(null);
    setBusy(true);
    try {
      await api("/auth/password-reset", { method: "POST", body: { token, new_password: password } });
      setDone(true);
      setPassword("");
      setConfirm("");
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
          <Link href="/reset-password" locale={locale === "ar" ? "en" : "ar"} className="text-sm text-brand-700 underline" onClick={(e) => {
            // Keep the token when switching language.
            if (token) {
              e.preventDefault();
              window.location.assign(`/${locale === "ar" ? "en" : "ar"}/reset-password#token=${encodeURIComponent(token)}`);
            }
          }}>
            {t("otherLanguage")}
          </Link>
        </div>
        {done ? (
          <div className="space-y-4">
            <Notice>{t("done")}</Notice>
            <Link href="/login" className="inline-flex rounded-md bg-brand-600 px-3 py-2 text-sm font-medium text-white hover:bg-brand-700">
              {t("signIn")}
            </Link>
          </div>
        ) : !ready ? null : !token ? (
          <div className="space-y-4">
            <Notice tone="amber">{t("missingToken")}</Notice>
            <Link href="/login" className="text-sm text-brand-700 underline">{t("signIn")}</Link>
          </div>
        ) : (
          <form onSubmit={submit} className="space-y-4">
            <Field label={t("newPassword")} hint={t("passwordRules", { min: MIN_PASSWORD_LENGTH })}>
              <Input type="password" autoComplete="new-password" required value={password} onChange={(e) => setPassword(e.target.value)} dir="ltr" />
            </Field>
            <Field label={t("confirmPassword")}>
              <Input type="password" autoComplete="new-password" required value={confirm} onChange={(e) => setConfirm(e.target.value)} dir="ltr" />
            </Field>
            {localError && (
              <div role="alert" className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">{localError}</div>
            )}
            <ErrorBox error={error} />
            <Button type="submit" busy={busy} className="w-full">
              {t("submit")}
            </Button>
            <p className="text-center text-sm">
              <Link href="/login" className="text-brand-700 underline">{t("backToSignIn")}</Link>
            </p>
          </form>
        )}
      </div>
    </div>
  );
}
