"use client";

import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { StatusBadge } from "@/components/academic";
import { Badge, Card, PageHeader, Query, Table, Td } from "@/components/ui";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";
import type { Items } from "@/lib/types";

type Assessment = { id: string; type: string; title: string; due_at: string | null; course_code: string; max_points: string; submission_status: string | null; submitted_at: string | null; score: string | null; max_attempts: number; has_feedback: boolean };

export default function AssessmentsPage() {
  const t = useTranslations("student.assessments");
  const ts = useTranslations("status");
  const tl = useTranslations("learn.assessments");
  const fmt = useFmt();
  const list = useQuery({ queryKey: ["assessments"], queryFn: () => api<Items<Assessment>>("/me/assessments") });
  return (
    <div>
      <PageHeader title={t("title")} subtitle={t("subtitle")} />
      <Card>
        <Query query={list}>
          {(data) => (
            <Table head={[t("course"), t("titleCol"), t("type"), t("due"), t("status"), t("score")]} empty={!data.items.length}>
              {data.items.map((a) => {
                const submitted = a.submission_status && a.submission_status !== "in_progress";
                const overdue = !submitted && a.due_at && new Date(a.due_at) < new Date();
                return (
                  <tr key={a.id}>
                    <Td><span dir="ltr">{a.course_code}</span></Td>
                    <Td><Link className="font-medium text-brand-700" href={`/student/assessments/${a.id}`}>{a.title}</Link></Td>
                    <Td>{ts.has(a.type) ? ts(a.type) : a.type}</Td>
                    <Td>{fmt.dateTime(a.due_at)}</Td>
                    <Td>
                      <span className="flex flex-wrap items-center gap-1">
                        {a.submission_status === "in_progress" && !overdue && <StatusBadge status="open" />}
                        {a.submission_status ? <StatusBadge status={a.submission_status} /> : overdue ? <StatusBadge status="expired" /> : <StatusBadge status="open" />}
                        {a.has_feedback && <Badge tone="blue">{tl("feedback")}</Badge>}
                      </span>
                      {a.type === "quiz" && a.max_attempts > 1 && <div className="mt-1 text-xs text-slate-500">{tl("attemptsAllowed", { n: a.max_attempts })}</div>}
                    </Td>
                    <Td>{a.score !== null ? `${fmt.number(a.score)} / ${fmt.number(a.max_points)}` : "—"}</Td>
                  </tr>
                );
              })}
            </Table>
          )}
        </Query>
      </Card>
    </div>
  );
}
