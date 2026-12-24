"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { StatusBadge } from "@/components/academic";
import { Button, Card, ErrorBox, PageHeader, Query, Select, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";
import type { Items } from "@/lib/types";

type Request = {
  id: string; type: string; status: string; created_at: string; student_name_en: string; student_name_ar: string | null; student_number: string | null;
  current_role: string | null; can_decide: boolean; payload: { reason?: string; note?: string; responses?: string[] };
  steps: { step_no: number; assignee_role: string; decision: string | null; comment: string | null }[] | null;
};

export default function RequestQueue() {
  const t = useTranslations("admin.requests");
  const tt = useTranslations("requestType");
  const tr = useTranslations("roles");
  const fmt = useFmt();
  const client = useQueryClient();
  const [status, setStatus] = useState("open");
  const [comments, setComments] = useState<Record<string, string>>({});
  const list = useQuery({ queryKey: ["request-queue", status], queryFn: () => api<Items<Request>>("/requests", { query: { status } }) });
  const decide = useMutation({
    mutationFn: (args: { id: string; decision: string }) => api(`/requests/${args.id}/decision`, { method: "POST", body: { decision: args.decision, comment: comments[args.id] || null } }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["request-queue"] }),
  });
  return (
    <div>
      <PageHeader title={t("title")} subtitle={t("subtitle")} actions={
        <Select value={status} onChange={(e) => setStatus(e.target.value)} className="!w-40">
          <option value="open">{t("open")}</option>
          <option value="closed">{t("closed")}</option>
        </Select>
      } />
      <ErrorBox error={decide.error} />
      <Query query={list}>
        {(data) => (
          <div className="space-y-4">
            {!data.items.length && <Card><p className="text-sm text-slate-500">{t("none")}</p></Card>}
            {data.items.map((r) => (
              <Card key={r.id} title={<span>{tt(r.type)} · {fmt.name(r.student_name_en, r.student_name_ar)} <span className="text-sm font-normal text-slate-500" dir="ltr">{r.student_number}</span></span>} actions={<StatusBadge status={r.status} />}>
                <p className="text-sm">{r.payload.reason ?? r.payload.note}</p>
                {r.payload.responses?.map((response, i) => <p key={i} className="mt-1 text-sm text-brand-900">↳ {response}</p>)}
                <p className="mt-2 text-xs text-slate-500">{fmt.dateTime(r.created_at)} · {t("currentStep")}: {r.current_role ? tr(r.current_role) : "—"}</p>
                <ul className="mt-1 text-xs text-slate-500">
                  {r.steps?.filter((s) => s.decision).map((s) => <li key={s.step_no}>{tr(s.assignee_role)}: {s.decision}{s.comment && ` — ${s.comment}`}</li>)}
                </ul>
                {r.can_decide && (
                  <div className="mt-3 space-y-2">
                    <Textarea rows={2} placeholder={t("comment")} value={comments[r.id] ?? ""} onChange={(e) => setComments({ ...comments, [r.id]: e.target.value })} />
                    <div className="flex flex-wrap gap-2">
                      <Button busy={decide.isPending && decide.variables?.id === r.id} onClick={() => decide.mutate({ id: r.id, decision: "approve" })}>{t("approve")}</Button>
                      <Button variant="secondary" disabled={!comments[r.id]} onClick={() => decide.mutate({ id: r.id, decision: "return_for_information" })}>{t("returnInfo")}</Button>
                      <Button variant="danger" disabled={!comments[r.id]} onClick={() => decide.mutate({ id: r.id, decision: "reject" })}>{t("reject")}</Button>
                    </div>
                    <p className="text-xs text-slate-500">{t("routingNote")}</p>
                  </div>
                )}
              </Card>
            ))}
          </div>
        )}
      </Query>
    </div>
  );
}
