"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { StatusBadge } from "@/components/academic";
import { Badge, Button, Card, ErrorBox, Input, Notice, PageHeader, Query, Select, Table, Td } from "@/components/ui";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";
import { can, useMe } from "@/lib/session";
import type { Items } from "@/lib/types";

type Alert = { id: string; status: string; action_note: string | null; student_user_id: string; full_name_en: string; full_name_ar: string | null; student_number: string | null; risk_score: string; risk_level: string; top_factors: { factor: string }[]; course_code: string | null; data_source: string; model_version: string };

export default function RiskAlerts() {
  const t = useTranslations("admin.risk");
  const tf = useTranslations("factor");
  const fmt = useFmt();
  const me = useMe();
  const client = useQueryClient();
  const [status, setStatus] = useState("open");
  const [notes, setNotes] = useState<Record<string, string>>({});
  const list = useQuery({ queryKey: ["risk", status], queryFn: () => api<Items<Alert>>("/risk-alerts", { query: { status } }) });
  const update = useMutation({
    mutationFn: (args: { id: string; status: string }) => api(`/risk-alerts/${args.id}`, { method: "PATCH", body: { status: args.status, action_note: notes[args.id] } }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["risk"] }),
  });
  return (
    <div>
      <PageHeader title={t("title")} subtitle={t("subtitle")} actions={
        <Select value={status} onChange={(e) => setStatus(e.target.value)} className="!w-44">
          {["open", "acknowledged", "closed", "all"].map((s) => <option key={s} value={s}>{t(`filter.${s}`)}</option>)}
        </Select>
      } />
      <div className="mb-4"><Notice tone="amber">{t("syntheticNote")}</Notice></div>
      <ErrorBox error={update.error} />
      <Card>
        <Query query={list}>
          {(data) => (
            <Table head={[t("student"), t("course"), t("risk"), t("factors"), t("status"), ""]} empty={!data.items.length}>
              {data.items.map((a) => (
                <tr key={a.id}>
                  <Td><Link className="text-brand-700" href={`/admin/students/${a.student_user_id}`}>{fmt.name(a.full_name_en, a.full_name_ar)}</Link><div className="text-xs text-slate-500" dir="ltr">{a.student_number}</div></Td>
                  <Td><span dir="ltr">{a.course_code ?? "—"}</span></Td>
                  <Td><StatusBadge status={a.risk_level} /> <span className="text-xs">{fmt.number(a.risk_score)}</span>{a.data_source === "synthetic" && <div><Badge>{t("synthetic")}</Badge></div>}</Td>
                  <Td className="text-xs">{a.top_factors.map((f) => (tf.has(f.factor) ? tf(f.factor) : f.factor)).join(", ")}</Td>
                  <Td><StatusBadge status={a.status} />{a.action_note && <div className="text-xs italic text-slate-500">{a.action_note}</div>}</Td>
                  <Td>
                    {can(me.data, "risk_alert:update") && a.status !== "closed" && (
                      <div className="flex min-w-48 flex-col gap-2">
                        <Input placeholder={t("note")} value={notes[a.id] ?? ""} onChange={(e) => setNotes({ ...notes, [a.id]: e.target.value })} />
                        <div className="flex gap-2">
                          {a.status === "open" && <Button variant="secondary" disabled={(notes[a.id] ?? "").length < 3} onClick={() => update.mutate({ id: a.id, status: "acknowledged" })}>{t("acknowledge")}</Button>}
                          <Button disabled={(notes[a.id] ?? "").length < 3} onClick={() => update.mutate({ id: a.id, status: "closed" })}>{t("close")}</Button>
                        </div>
                      </div>
                    )}
                  </Td>
                </tr>
              ))}
            </Table>
          )}
        </Query>
      </Card>
    </div>
  );
}
