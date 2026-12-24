"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { StatusBadge } from "@/components/academic";
import { Button, Card, ErrorBox, Field, Notice, PageHeader, Query, Select, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";
import type { Items } from "@/lib/types";

const TYPES = ["course_withdrawal", "late_add_drop", "prerequisite_waiver", "grade_review", "incomplete_grade", "general"];
type Step = { step_no: number; assignee_role: string; decision: string | null; comment: string | null; decided_at: string | null };
type Request = { id: string; type: string; status: string; created_at: string; payload: { reason?: string; responses?: string[] }; steps: Step[] | null };

export default function RequestsPage() {
  const t = useTranslations("student.requests");
  const tt = useTranslations("requestType");
  const tr = useTranslations("roles");
  const fmt = useFmt();
  const client = useQueryClient();
  const [type, setType] = useState(TYPES[0]);
  const [reason, setReason] = useState("");
  const [responses, setResponses] = useState<Record<string, string>>({});
  const list = useQuery({ queryKey: ["my-requests"], queryFn: () => api<Items<Request>>("/me/requests") });
  const create = useMutation({
    mutationFn: () => api("/requests", { method: "POST", idempotent: true, body: { type, reason } }),
    onSuccess: () => {
      setReason("");
      client.invalidateQueries({ queryKey: ["my-requests"] });
    },
  });
  const respond = useMutation({
    mutationFn: (id: string) => api(`/requests/${id}/respond`, { method: "POST", body: { response: responses[id] } }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["my-requests"] }),
  });
  return (
    <div className="space-y-6">
      <PageHeader title={t("title")} subtitle={t("subtitle")} />
      <Card title={t("new")}>
        <div className="grid gap-4 md:grid-cols-3">
          <Field label={t("type")}>
            <Select value={type} onChange={(e) => setType(e.target.value)}>
              {TYPES.map((value) => <option key={value} value={value}>{tt(value)}</option>)}
            </Select>
          </Field>
          <div className="md:col-span-2">
            <Field label={t("reason")} hint={t("reasonHint")}>
              <Textarea rows={3} value={reason} onChange={(e) => setReason(e.target.value)} />
            </Field>
          </div>
        </div>
        <div className="mt-3 flex items-center gap-3">
          <Button busy={create.isPending} disabled={reason.trim().length < 5} onClick={() => create.mutate()}>{t("submit")}</Button>
          {create.isSuccess && <Notice>{t("submitted")}</Notice>}
        </div>
        <div className="mt-3"><ErrorBox error={create.error} /></div>
      </Card>
      <Card title={t("mine")}>
        <Query query={list}>
          {(data) =>
            data.items.length ? (
              <ul className="divide-y divide-slate-100">
                {data.items.map((r) => (
                  <li key={r.id} className="py-3 text-sm">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-medium">{tt(r.type)}</span>
                      <span className="flex items-center gap-2 text-slate-500">{fmt.dateTime(r.created_at)} <StatusBadge status={r.status} /></span>
                    </div>
                    {r.payload.reason && <p className="mt-1 text-slate-600">{r.payload.reason}</p>}
                    <ol className="mt-2 space-y-1 text-xs text-slate-600">
                      {r.steps?.map((s) => (
                        <li key={s.step_no}>
                          {t("step", { n: s.step_no })}: {tr(s.assignee_role)} — {s.decision ? <StatusBadge status={s.decision === "approve" ? "approved" : s.decision === "reject" ? "rejected" : s.decision === "forward" ? "in_review" : "needs_information"} /> : t("waiting")}
                          {s.comment && <span className="ms-1 italic">“{s.comment}”</span>}
                        </li>
                      ))}
                    </ol>
                    {r.status === "needs_information" && (
                      <div className="mt-2 flex gap-2">
                        <Textarea rows={2} value={responses[r.id] ?? ""} onChange={(e) => setResponses({ ...responses, [r.id]: e.target.value })} placeholder={t("respondPlaceholder")} />
                        <Button disabled={!responses[r.id]?.trim()} busy={respond.isPending} onClick={() => respond.mutate(r.id)}>{t("respond")}</Button>
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-slate-500">{t("none")}</p>
            )
          }
        </Query>
      </Card>
    </div>
  );
}
