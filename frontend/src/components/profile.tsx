"use client";

// The user's own profile (name, email, University ID, roles, language) and password change.

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useLocale, useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";
import { Badge, Button, Card, ErrorBox, Field, Input, Notice, PageHeader, Query, Select } from "@/components/ui";
import { usePathname, useRouter } from "@/i18n/routing";
import { api } from "@/lib/api";
import { useMe } from "@/lib/session";
import type { Me } from "@/lib/types";

export const MIN_PASSWORD_LENGTH = 12;

export function ProfilePage() {
  const t = useTranslations("platform.profile");
  const tr = useTranslations("roles");
  const me = useMe();
  const locale = useLocale();
  const router = useRouter();
  const pathname = usePathname();
  const client = useQueryClient();
  const [language, setLanguage] = useState<"en" | "ar" | null>(null);
  const saveLanguage = useMutation({
    mutationFn: (value: "en" | "ar") => api<{ preferred_locale: "en" | "ar" }>("/me", { method: "PATCH", body: { preferred_locale: value } }),
    onSuccess: (result) => {
      client.setQueryData<Me | null>(["me"], (old) => (old ? { ...old, preferred_locale: result.preferred_locale } : old));
      setLanguage(null);
      if (result.preferred_locale !== locale) router.replace(pathname, { locale: result.preferred_locale });
    },
  });

  return (
    <div className="space-y-6">
      <PageHeader title={t("title")} subtitle={t("subtitle")} />
      <Query query={me}>
        {(user) =>
          user && (
            <div className="grid gap-6 lg:grid-cols-2">
              <Card title={t("profileTitle")}>
                <dl className="grid grid-cols-1 gap-3 text-sm sm:grid-cols-3">
                  <dt className="font-medium text-slate-600">{t("nameEn")}</dt>
                  <dd className="sm:col-span-2">{user.full_name_en}</dd>
                  <dt className="font-medium text-slate-600">{t("nameAr")}</dt>
                  <dd className="sm:col-span-2" dir="rtl">{user.full_name_ar || "—"}</dd>
                  <dt className="font-medium text-slate-600">{t("email")}</dt>
                  <dd className="sm:col-span-2"><span dir="ltr">{user.email}</span></dd>
                  <dt className="font-medium text-slate-600">{t("universityId")}</dt>
                  <dd className="sm:col-span-2"><span dir="ltr">{user.university_id || "—"}</span></dd>
                  <dt className="font-medium text-slate-600">{t("roles")}</dt>
                  <dd className="flex flex-wrap gap-1 sm:col-span-2">
                    {user.roles.map((role) => <Badge key={role} tone="blue">{tr(role)}</Badge>)}
                  </dd>
                </dl>
                <p className="mt-4 text-xs text-slate-500">{t("managedNote")}</p>
                <form
                  className="mt-4 flex flex-wrap items-end gap-2 border-t border-slate-100 pt-4"
                  onSubmit={(event) => {
                    event.preventDefault();
                    saveLanguage.mutate(language ?? user.preferred_locale);
                  }}
                >
                  <div className="min-w-48 flex-1">
                    <Field label={t("language")} hint={t("languageHint")}>
                      <Select value={language ?? user.preferred_locale} onChange={(e) => setLanguage(e.target.value as "en" | "ar")}>
                        <option value="en">English</option>
                        <option value="ar">العربية</option>
                      </Select>
                    </Field>
                  </div>
                  <Button type="submit" variant="secondary" busy={saveLanguage.isPending} disabled={!language || language === user.preferred_locale}>
                    {t("saveLanguage")}
                  </Button>
                </form>
                <div className="mt-3 space-y-2">
                  {saveLanguage.isSuccess && <Notice>{t("languageSaved")}</Notice>}
                  <ErrorBox error={saveLanguage.error} />
                </div>
              </Card>
              <ChangePassword />
            </div>
          )
        }
      </Query>
    </div>
  );
}

function ChangePassword() {
  const t = useTranslations("platform.profile");
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [localError, setLocalError] = useState<string | null>(null);
  const change = useMutation({
    mutationFn: () => api("/me/password", { method: "POST", body: { current_password: current, new_password: next } }),
    onSuccess: () => {
      setCurrent("");
      setNext("");
      setConfirm("");
    },
  });
  function submit(event: FormEvent) {
    event.preventDefault();
    change.reset();
    if (next.length < MIN_PASSWORD_LENGTH) return setLocalError(t("tooShort", { min: MIN_PASSWORD_LENGTH }));
    if (next !== confirm) return setLocalError(t("mismatch"));
    setLocalError(null);
    change.mutate();
  }
  return (
    <Card title={t("securityTitle")}>
      <h3 className="mb-3 text-sm font-semibold text-slate-800">{t("changePassword")}</h3>
      <form onSubmit={submit} className="space-y-3">
        <Field label={t("currentPassword")}>
          <Input type="password" autoComplete="current-password" required value={current} onChange={(e) => setCurrent(e.target.value)} dir="ltr" />
        </Field>
        <Field label={t("newPassword")} hint={t("passwordRules", { min: MIN_PASSWORD_LENGTH })}>
          <Input type="password" autoComplete="new-password" required value={next} onChange={(e) => setNext(e.target.value)} dir="ltr" />
        </Field>
        <Field label={t("confirmPassword")}>
          <Input type="password" autoComplete="new-password" required value={confirm} onChange={(e) => setConfirm(e.target.value)} dir="ltr" />
        </Field>
        {localError && (
          <div role="alert" className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">{localError}</div>
        )}
        <ErrorBox error={change.error} />
        {change.isSuccess && <Notice>{t("passwordChanged")}</Notice>}
        <Button type="submit" busy={change.isPending} disabled={!current || !next || !confirm}>
          {t("changePassword")}
        </Button>
      </form>
    </Card>
  );
}
