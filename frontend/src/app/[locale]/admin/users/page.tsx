"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useLocale, useTranslations } from "next-intl";
import { useState } from "react";
import { StatusBadge } from "@/components/academic";
import { Button, Card, ErrorBox, Field, Input, Modal, Notice, PageHeader, Query, Select, Table, Td } from "@/components/ui";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";
import { can, useMe } from "@/lib/session";
import type { Items, Page } from "@/lib/types";

type User = { id: string; email: string; university_id: string | null; full_name_en: string; full_name_ar: string | null; status: string; last_login_at: string | null; roles: string[]; can_manage: boolean };
type Reset = { token: string; expires_at: string; email: string };
const UNIVERSITY_ID = /^[A-Za-z0-9][A-Za-z0-9-]{2,31}$/;
type Option = { id: string; code: string; name_en: string; name_ar: string };

export default function UsersPage() {
  const t = useTranslations("admin.users");
  const tp = useTranslations("platform.users");
  const locale = useLocale();
  const tr = useTranslations("roles");
  const fmt = useFmt();
  const me = useMe();
  const client = useQueryClient();
  const [q, setQ] = useState("");
  const [role, setRole] = useState("");
  const [cursor, setCursor] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ email: "", university_id: "", full_name_en: "", full_name_ar: "", role: "student", password: "", program_id: "", department_id: "" });
  const [grantFor, setGrantFor] = useState<User | null>(null);
  const [grantDept, setGrantDept] = useState("");
  const users = useQuery({ queryKey: ["users", q, role, cursor], queryFn: () => api<Page<User>>("/users", { query: { q, role, cursor, limit: 25 } }) });
  const programs = useQuery({ queryKey: ["programs"], queryFn: () => api<Items<Option>>("/programs") });
  const departments = useQuery({ queryKey: ["departments"], queryFn: () => api<Items<Option>>("/departments") });
  const writable = can(me.data, "user:write");
  // Registrars (account:manage_academic) create student and instructor accounts only.
  const creatable = writable ? ["student", "instructor", "registrar", "admin"] : can(me.data, "account:manage_academic") ? ["student", "instructor"] : [];
  const [reset, setReset] = useState<(Reset & { name: string }) | null>(null);
  const [copied, setCopied] = useState(false);
  const refresh = () => client.invalidateQueries({ queryKey: ["users"] });
  const create = useMutation({
    mutationFn: () => api("/users", { method: "POST", body: { ...form, university_id: form.university_id.trim(), preferred_locale: locale, full_name_ar: form.full_name_ar || null, program_id: form.program_id || null, department_id: form.department_id || null } }),
    onSuccess: () => { setOpen(false); setForm({ ...form, email: "", university_id: "", full_name_en: "", full_name_ar: "", password: "" }); refresh(); },
  });
  const setStatus = useMutation({
    mutationFn: (args: { id: string; status: string }) => api(`/users/${args.id}`, { method: "PATCH", body: { status: args.status } }),
    onSuccess: refresh,
  });
  const grant = useMutation({
    mutationFn: () => api(`/users/${grantFor?.id}/roles`, { method: "POST", body: { role: "dept_head", department_id: grantDept } }),
    onSuccess: () => { setGrantFor(null); refresh(); },
  });
  const startReset = useMutation({
    mutationFn: (u: User) => api<Reset>(`/users/${u.id}/password-reset`, { method: "POST" }),
    onSuccess: (data, u) => { setCopied(false); setReset({ ...data, name: fmt.name(u.full_name_en, u.full_name_ar) }); },
  });
  const resetLink = reset ? `${window.location.origin}/${locale}/reset-password#token=${encodeURIComponent(reset.token)}` : "";
  async function copyLink() {
    try {
      await navigator.clipboard.writeText(resetLink);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }
  return (
    <div>
      <PageHeader title={t("title")} subtitle={t("subtitle")} actions={creatable.length > 0 && <Button onClick={() => setOpen(true)}>{t("new")}</Button>} />
      {create.isSuccess && <div className="mb-4"><Notice>{t("created")}</Notice></div>}
      <ErrorBox error={setStatus.error || grant.error || startReset.error} />
      <Card>
        <div className="mb-4 grid gap-3 sm:grid-cols-3">
          <Input placeholder={tp("search")} aria-label={tp("search")} value={q} onChange={(e) => { setQ(e.target.value); setCursor(null); }} />
          <Select aria-label={t("role")} value={role} onChange={(e) => { setRole(e.target.value); setCursor(null); }}>
            <option value="">{t("allRoles")}</option>
            {["student", "instructor", "dept_head", "registrar", "admin"].map((r) => <option key={r} value={r}>{tr(r)}</option>)}
          </Select>
        </div>
        <p className="-mt-2 mb-4 text-xs text-slate-500">{tp("searchHint")}</p>
        <Query query={users}>
          {(data) => (
            <>
              <Table head={[t("name"), tp("universityId"), t("email"), t("roles"), t("status"), t("lastLogin"), ""]} empty={!data.items.length}>
                {data.items.map((u) => (
                  <tr key={u.id}>
                    <Td>{fmt.name(u.full_name_en, u.full_name_ar)}</Td>
                    <Td><span dir="ltr">{u.university_id ?? "—"}</span></Td>
                    <Td><span dir="ltr">{u.email}</span></Td>
                    <Td>{u.roles.map((r) => tr(r)).join(", ")}</Td>
                    <Td><StatusBadge status={u.status} /></Td>
                    <Td>{fmt.dateTime(u.last_login_at)}</Td>
                    <Td className="text-end">
                      {u.can_manage && (
                        <div className="flex flex-wrap justify-end gap-2">
                          {writable && u.roles.includes("instructor") && !u.roles.includes("dept_head") && <Button variant="ghost" onClick={() => setGrantFor(u)}>{t("makeHead")}</Button>}
                          <Button variant="secondary" onClick={() => setStatus.mutate({ id: u.id, status: u.status === "active" ? "deactivated" : "active" })}>
                            {u.status === "active" ? t("deactivate") : t("activate")}
                          </Button>
                          {u.status === "active" && (
                            <Button variant="secondary" busy={startReset.isPending && startReset.variables?.id === u.id} onClick={() => startReset.mutate(u)}>
                              {tp("resetPassword")}
                            </Button>
                          )}
                        </div>
                      )}
                    </Td>
                  </tr>
                ))}
              </Table>
              <div className="mt-3 flex justify-end gap-2">
                {cursor && <Button variant="secondary" onClick={() => setCursor(null)}>{t("first")}</Button>}
                {data.next_cursor && <Button variant="secondary" onClick={() => setCursor(data.next_cursor)}>{t("next")}</Button>}
              </div>
            </>
          )}
        </Query>
      </Card>
      <Modal title={t("new")} open={open} onClose={() => setOpen(false)}>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label={t("email")}><Input type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} dir="ltr" /></Field>
          <Field label={tp("universityId")} hint={tp("universityIdHint")}>
            <Input value={form.university_id} maxLength={32} pattern="[A-Za-z0-9][A-Za-z0-9\-]{2,31}" onChange={(e) => setForm({ ...form, university_id: e.target.value })} dir="ltr" />
          </Field>
          <Field label={t("role")}>
            <Select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
              {creatable.map((r) => <option key={r} value={r}>{tr(r)}</option>)}
            </Select>
          </Field>
          <Field label={t("nameEn")}><Input value={form.full_name_en} onChange={(e) => setForm({ ...form, full_name_en: e.target.value })} /></Field>
          <Field label={t("nameAr")}><Input value={form.full_name_ar} onChange={(e) => setForm({ ...form, full_name_ar: e.target.value })} dir="rtl" /></Field>
          {form.role === "student" && (
            <Field label={t("program")}>
              <Select value={form.program_id} onChange={(e) => setForm({ ...form, program_id: e.target.value })}>
                <option value="">—</option>
                {programs.data?.items.map((p) => <option key={p.id} value={p.id}>{p.code}</option>)}
              </Select>
            </Field>
          )}
          {form.role === "instructor" && (
            <Field label={t("department")}>
              <Select value={form.department_id} onChange={(e) => setForm({ ...form, department_id: e.target.value })}>
                <option value="">—</option>
                {departments.data?.items.map((d) => <option key={d.id} value={d.id}>{d.code}</option>)}
              </Select>
            </Field>
          )}
          <Field label={t("password")} hint={tp("passwordHint")}><Input type="password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} dir="ltr" /></Field>
        </div>
        <p className="mt-3 text-xs text-slate-500">{tp("managedNote")}</p>
        {writable && <p className="mt-1 text-xs text-slate-500">{t("privilegedNote")}</p>}
        <div className="mt-3"><ErrorBox error={create.error} /></div>
        <Button className="mt-3" busy={create.isPending} disabled={!form.email || !UNIVERSITY_ID.test(form.university_id.trim()) || !form.full_name_en || form.password.length < 12} onClick={() => create.mutate()}>{t("create")}</Button>
      </Modal>
      <Modal title={tp("resetTitle")} open={!!reset} onClose={() => setReset(null)}>
        {reset && (
          <div className="space-y-3 text-sm">
            <p>{tp("resetFor", { name: reset.name, email: reset.email })}</p>
            <Field label={tp("resetLink")}>
              <Input readOnly value={resetLink} dir="ltr" onFocus={(e) => e.target.select()} />
            </Field>
            <p className="text-slate-600">{tp("resetExpires", { date: fmt.dateTime(reset.expires_at) })}</p>
            <div className="flex flex-wrap items-center gap-2">
              <Button onClick={copyLink}>{tp("copy")}</Button>
              {copied && <span role="status" className="text-emerald-700">{tp("copied")}</span>}
            </div>
            <Notice tone="amber">{tp("resetOnce")}</Notice>
          </div>
        )}
      </Modal>
      <Modal title={t("makeHead")} open={!!grantFor} onClose={() => setGrantFor(null)}>
        <p className="mb-3 text-sm">{grantFor?.full_name_en}</p>
        <Field label={t("department")}>
          <Select value={grantDept} onChange={(e) => setGrantDept(e.target.value)}>
            <option value="">—</option>
            {departments.data?.items.map((d) => <option key={d.id} value={d.id}>{d.code} — {fmt.name(d.name_en, d.name_ar)}</option>)}
          </Select>
        </Field>
        <Button className="mt-3" disabled={!grantDept} busy={grant.isPending} onClick={() => grant.mutate()}>{t("grant")}</Button>
      </Modal>
    </div>
  );
}
