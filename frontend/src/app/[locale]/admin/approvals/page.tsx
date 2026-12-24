"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { StatusBadge } from "@/components/academic";
import { Button, Card, ErrorBox, Input, PageHeader, Query, Select, Table, Td } from "@/components/ui";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";
import type { Items } from "@/lib/types";

type Approval = {
  id: string; operation: string; status: string; reason: string | null; created_at: string; expires_at: string;
  requested_by_name: string; decided_by_name: string | null; can_decide: boolean;
  payload: Record<string, string>;
  summary: Record<string, string | number | null> | null;
};

export default function ApprovalsPage() {
  const t = useTranslations("admin.approvals");
  const to = useTranslations("operation");
  const fmt = useFmt();
  const client = useQueryClient();
  const [status, setStatus] = useState("pending");
  const [reasons, setReasons] = useState<Record<string, string>>({});
  const list = useQuery({ queryKey: ["approvals", status], queryFn: () => api<Items<Approval>>("/approvals", { query: { status } }) });
  const decide = useMutation({
    mutationFn: (args: { id: string; decision: "approve" | "reject" }) =>
      api(`/approvals/${args.id}/decision`, { method: "POST", body: { decision: args.decision, reason: reasons[args.id] || null } }),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["approvals"] });
      client.invalidateQueries({ queryKey: ["summary"] });
    },
  });
  const describe = (a: Approval) => {
    const s = a.summary ?? {};
    if (a.operation === "grade.amend")
      return t("gradeAmend", { course: String(s.course_code), student: String(s.student), from: `${s.current_letter} (${fmt.number(s.current_score)})`, to: `${s.proposed_letter} (${fmt.number(s.proposed_score)})` }) + (s.reason ? ` — ${s.reason}` : "");
    if (a.operation === "registration.override")
      return t("override", { student: String(s.student), course: `${s.course_code}-${s.section_code}`, enrolled: Number(s.enrolled), capacity: Number(s.capacity) }) + (a.payload.reason ? ` — ${a.payload.reason}` : "");
    return JSON.stringify(a.payload);
  };
  return (
    <div>
      <PageHeader title={t("title")} subtitle={t("subtitle")} actions={
        <Select value={status} onChange={(e) => setStatus(e.target.value)} className="!w-48">
          {["pending", "approved", "rejected", "expired"].map((s) => <option key={s} value={s}>{t(`filter.${s}`)}</option>)}
        </Select>
      } />
      <ErrorBox error={decide.error} />
      <Card>
        <Query query={list}>
          {(data) => (
            <Table head={[t("operation"), t("details"), t("requestedBy"), t("dates"), t("status"), ""]} empty={!data.items.length}>
              {data.items.map((a) => (
                <tr key={a.id}>
                  <Td>{to.has(a.operation) ? to(a.operation) : a.operation}</Td>
                  <Td className="max-w-md">{describe(a)}</Td>
                  <Td>{a.requested_by_name}</Td>
                  <Td className="text-xs">{fmt.dateTime(a.created_at)}<br />{t("expires")}: {fmt.dateTime(a.expires_at)}</Td>
                  <Td><StatusBadge status={a.status} />{a.decided_by_name && <div className="text-xs text-slate-500">{a.decided_by_name}</div>}{a.reason && <div className="text-xs italic text-slate-500">{a.reason}</div>}</Td>
                  <Td>
                    {a.can_decide ? (
                      <div className="flex min-w-48 flex-col gap-2">
                        <Input placeholder={t("reason")} value={reasons[a.id] ?? ""} onChange={(e) => setReasons({ ...reasons, [a.id]: e.target.value })} />
                        <div className="flex gap-2">
                          <Button busy={decide.isPending && decide.variables?.id === a.id && decide.variables.decision === "approve"} onClick={() => decide.mutate({ id: a.id, decision: "approve" })}>{t("approve")}</Button>
                          <Button variant="danger" disabled={!reasons[a.id]} onClick={() => decide.mutate({ id: a.id, decision: "reject" })}>{t("reject")}</Button>
                        </div>
                      </div>
                    ) : a.status === "pending" ? (
                      <span className="text-xs text-slate-500">{t("waitingOther")}</span>
                    ) : null}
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
