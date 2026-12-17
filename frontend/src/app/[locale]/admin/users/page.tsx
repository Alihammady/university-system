"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { StatusBadge } from "@/components/academic";
import { Button, Card, ErrorBox, Field, Input, Modal, Notice, PageHeader, Query, Select, Table, Td } from "@/components/ui";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";
import { can, useMe } from "@/lib/session";
import type { Items, Page } from "@/lib/types";

type User = { id: string; email: string; full_name_en: string; full_name_ar: string | null; status: string; last_login_at: string | null; roles: string[] };
type Option = { id: string; code: string; name_en: string; name_ar: string };

export default function UsersPage() {
  const t = useTranslations("admin.users");
  const tr = useTranslations("roles");
  const fmt = useFmt();
  const me = useMe();
  const client = useQueryClient();
  const [q, setQ] = useState("");
  const [role, setRole] = useState("");
  const [cursor, setCursor] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ email: "", full_name_en: "", full_name_ar: "", role: "student", password: "", program_id: "", department_id: "" });
  const [grantFor, setGrantFor] = useState<User | null>(null);
  const [grantDept, setGrantDept] = useState("");
  const users = useQuery({ queryKey: ["users", q, role, cursor], queryFn: () => api<Page<User>>("/users", { query: { q, role, cursor, limit: 25 } }) });
  const programs = useQuery({ queryKey: ["programs"], queryFn: () => api<Items<Option>>("/programs") });
  const departments = useQuery({ queryKey: ["departments"], queryFn: () => api<Items<Option>>("/departments") });
  const writable = can(me.data, "user:write");
  const refresh = () => client.invalidateQueries({ queryKey: ["users"] });
  const create = useMutation({
    mutationFn: () => api("/users", { method: "POST", body: { ...form, full_name_ar: form.full_name_ar || null, program_id: form.program_id || null, department_id: form.department_id || null } }),
    onSuccess: () => { setOpen(false); setForm({ ...form, email: "", full_name_en: "", full_name_ar: "", password: "" }); refresh(); },
  });
  const setStatus = useMutation({
    mutationFn: (args: { id: string; status: string }) => api(`/users/${args.id}`, { method: "PATCH", body: { status: args.status } }),
    onSuccess: refresh,
  });
  const grant = useMutation({
    mutationFn: () => api(`/users/${grantFor?.id}/roles`, { method: "POST", body: { role: "dept_head", department_id: grantDept } }),
    onSuccess: () => { setGrantFor(null); refresh(); },
  });
  return (
    <div>
      <PageHeader title={t("title")} subtitle={t("subtitle")} actions={writable && <Button onClick={() => setOpen(true)}>{t("new")}</Button>} />
      {create.isSuccess && <div className="mb-4"><Notice>{t("created")}</Notice></div>}
      <ErrorBox error={setStatus.error || grant.error} />
      <Card>
        <div className="mb-4 grid gap-3 sm:grid-cols-3">
          <Input placeholder={t("search")} value={q} onChange={(e) => { setQ(e.target.value); setCursor(null); }} />
          <Select value={role} onChange={(e) => { setRole(e.target.value); setCursor(null); }}>
            <option value="">{t("allRoles")}</option>
            {["student", "instructor", "dept_head", "registrar", "admin"].map((r) => <option key={r} value={r}>{tr(r)}</option>)}
          </Select>
        </div>
        <Query query={users}>
          {(data) => (
            <>
              <Table head={[t("name"), t("email"), t("roles"), t("status"), t("lastLogin"), ""]} empty={!data.items.length}>
                {data.items.map((u) => (
                  <tr key={u.id}>
                    <Td>{fmt.name(u.full_name_en, u.full_name_ar)}</Td>
                    <Td><span dir="ltr">{u.email}</span></Td>
                    <Td>{u.roles.map((r) => tr(r)).join(", ")}</Td>
                    <Td><StatusBadge status={u.status} /></Td>
                    <Td>{fmt.dateTime(u.last_login_at)}</Td>
                    <Td className="text-end">
                      {writable && u.id !== me.data?.id && (
                        <div className="flex justify-end gap-2">
                          {u.roles.includes("instructor") && !u.roles.includes("dept_head") && <Button variant="ghost" onClick={() => setGrantFor(u)}>{t("makeHead")}</Button>}
                          <Button variant="secondary" onClick={() => setStatus.mutate({ id: u.id, status: u.status === "active" ? "deactivated" : "active" })}>
                            {u.status === "active" ? t("deactivate") : t("activate")}
                          </Button>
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
          <Field label={t("role")}>
            <Select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
              {["student", "instructor", "registrar", "admin"].map((r) => <option key={r} value={r}>{tr(r)}</option>)}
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
          <Field label={t("password")} hint={t("passwordHint")}><Input type="password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} dir="ltr" /></Field>
        </div>
        <p className="mt-3 text-xs text-slate-500">{t("privilegedNote")}</p>
        <div className="mt-3"><ErrorBox error={create.error} /></div>
        <Button className="mt-3" busy={create.isPending} disabled={!form.email || !form.full_name_en || form.password.length < 10} onClick={() => create.mutate()}>{t("create")}</Button>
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
