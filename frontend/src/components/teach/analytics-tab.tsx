"use client";

// Section learning analytics (ADR-025): rule-based indicators, no ML.

import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";
import { Badge, Card, Field, Query, Select, Stat, Table, Td } from "@/components/ui";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";
import { num } from "./util";

type Reason = "low_progress" | "low_attendance" | "missing_work";
type Pct = number | string | null;
type StudentRow = {
  enrollment_id: string; full_name_en: string; full_name_ar: string | null; student_number: string | null;
  required_items: number; completed_items: number; progress_pct: number; avg_score_pct: Pct; attendance_pct: Pct;
  missing: number; last_activity_at: string | null; attention: Reason[];
};
type Analytics = {
  summary: { students: number; avg_progress_pct: Pct; avg_score_pct: Pct; avg_attendance_pct: Pct; needs_attention: number; progress_buckets: Record<string, number> };
  assessments: { id: string; title: string; type: string; due_at: string | null; max_points: string; submitted: number; avg_score_pct: Pct; late: number }[];
  modules: { id: string; title: string; position: number; required_items: number; completions: number; completion_pct: Pct }[];
  students: StudentRow[];
  rules: { low_progress_pct: number; low_attendance_pct: number; missing_limit: number };
};
type Sort = "name" | "progress" | "score" | "attendance" | "missing" | "activity";

const BUCKETS = ["0-24", "25-49", "50-74", "75-100"];

function Meter({ value, label }: { value: number | null; label: string }) {
  const width = value === null ? 0 : Math.max(0, Math.min(100, value));
  return (
    <div className="flex items-center gap-2">
      <div className="h-2 w-24 overflow-hidden rounded-full bg-slate-100" role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={value ?? undefined}>
        <div className="h-full rounded-full bg-brand-600" style={{ width: `${width}%` }} />
      </div>
    </div>
  );
}

export function AnalyticsTab({ sectionId }: { sectionId: string }) {
  const t = useTranslations("teach.analytics");
  const fmt = useFmt();
  const query = useQuery({ queryKey: ["section-analytics", sectionId], queryFn: () => api<Analytics>(`/sections/${sectionId}/analytics`) });
  const [onlyAttention, setOnlyAttention] = useState(false);
  const [sort, setSort] = useState<Sort>("name");
  const students = useMemo(() => {
    const rows = [...(query.data?.students ?? [])].filter((s) => !onlyAttention || s.attention.length);
    // Weakest first for the metric sorts, so students who need help come to the top.
    const low = (v: Pct) => num(v) ?? Number.POSITIVE_INFINITY;
    const by: Record<Sort, (a: StudentRow, b: StudentRow) => number> = {
      name: (a, b) => fmt.name(a.full_name_en, a.full_name_ar).localeCompare(fmt.name(b.full_name_en, b.full_name_ar), fmt.locale),
      progress: (a, b) => a.progress_pct - b.progress_pct,
      score: (a, b) => low(a.avg_score_pct) - low(b.avg_score_pct),
      attendance: (a, b) => low(a.attendance_pct) - low(b.attendance_pct),
      missing: (a, b) => b.missing - a.missing,
      activity: (a, b) => (a.last_activity_at ? Date.parse(a.last_activity_at) : 0) - (b.last_activity_at ? Date.parse(b.last_activity_at) : 0),
    };
    return rows.sort(by[sort]);
  }, [query.data, onlyAttention, sort, fmt]);
  const pct = (v: Pct) => (num(v) === null ? "—" : fmt.pct(num(v)));
  return (
    <Query query={query}>
      {(data) => {
        const total = Math.max(data.summary.students, 1);
        return (
          <div className="space-y-6">
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
              <Stat label={t("students")} value={data.summary.students} />
              <Stat label={t("avgProgress")} value={pct(data.summary.avg_progress_pct)} />
              <Stat label={t("avgScore")} value={pct(data.summary.avg_score_pct)} />
              <Stat label={t("avgAttendance")} value={pct(data.summary.avg_attendance_pct)} />
              <Stat label={t("needsAttention")} value={data.summary.needs_attention} tone={data.summary.needs_attention ? "red" : undefined} />
            </div>

            <div className="grid gap-6 lg:grid-cols-2">
              <Card title={t("distribution")}>
                <ul className="space-y-2 text-sm">
                  {BUCKETS.map((b) => {
                    const n = data.summary.progress_buckets[b] ?? 0;
                    return (
                      <li key={b} className="grid grid-cols-[6rem_1fr_3rem] items-center gap-3">
                        <span dir="ltr" className="text-start text-slate-600">{b}%</span>
                        <div className="h-3 overflow-hidden rounded-full bg-slate-100">
                          <div className="h-full rounded-full bg-brand-600" style={{ width: `${(100 * n) / total}%` }} />
                        </div>
                        <span className="text-end font-medium">{n}</span>
                      </li>
                    );
                  })}
                </ul>
                <p className="mt-3 text-xs text-slate-500">{t("distributionHint")}</p>
              </Card>
              <Card title={t("modules")}>
                <Table head={[t("module"), t("requiredItems"), t("completion")]} empty={!data.modules.length}>
                  {data.modules.map((m) => (
                    <tr key={m.id}>
                      <Td>{m.title}</Td>
                      <Td>{m.required_items}</Td>
                      <Td>
                        <div className="flex items-center gap-2">
                          <Meter value={num(m.completion_pct)} label={m.title} />
                          <span>{pct(m.completion_pct)}</span>
                        </div>
                      </Td>
                    </tr>
                  ))}
                </Table>
                <p className="mt-2 text-xs text-slate-500">{t("modulesHint")}</p>
              </Card>
            </div>

            <Card title={t("assessments")}>
              <Table head={[t("assessment"), t("due"), t("submitted"), t("avgScore"), t("late")]} empty={!data.assessments.length}>
                {data.assessments.map((a) => (
                  <tr key={a.id}>
                    <Td>{a.title} <span className="text-xs text-slate-500">({t(`types.${a.type === "quiz" ? "quiz" : "assignment"}`)})</span></Td>
                    <Td>{fmt.dateTime(a.due_at)}</Td>
                    <Td>{t("ofStudents", { n: a.submitted, total: data.summary.students })}</Td>
                    <Td>{pct(a.avg_score_pct)}</Td>
                    <Td>{a.late ? <Badge tone="amber">{a.late}</Badge> : 0}</Td>
                  </tr>
                ))}
              </Table>
            </Card>

            <Card
              title={t("studentsTitle")}
              actions={
                <div className="flex flex-wrap items-end gap-3">
                  <label className="flex items-center gap-2 text-sm">
                    <input type="checkbox" checked={onlyAttention} onChange={(e) => setOnlyAttention(e.target.checked)} />
                    {t("onlyAttention")}
                  </label>
                  <Field label={t("sortBy")}>
                    <Select value={sort} onChange={(e) => setSort(e.target.value as Sort)} className="!w-48">
                      {(["name", "progress", "score", "attendance", "missing", "activity"] as Sort[]).map((s) => <option key={s} value={s}>{t(`sorts.${s}`)}</option>)}
                    </Select>
                  </Field>
                </div>
              }
            >
              <p className="mb-3 text-xs text-slate-500">
                {t("rules", { progress: data.rules.low_progress_pct, attendance: data.rules.low_attendance_pct, missing: data.rules.missing_limit })}
              </p>
              <Table head={[t("student"), t("progress"), t("avgScore"), t("attendance"), t("missing"), t("lastActivity"), t("attention")]} empty={!students.length}>
                {students.map((s) => (
                  <tr key={s.enrollment_id} className={s.attention.length ? "bg-red-50/40" : undefined}>
                    <Td>{fmt.name(s.full_name_en, s.full_name_ar)}<div className="text-xs text-slate-500" dir="ltr">{s.student_number}</div></Td>
                    <Td>
                      <div className="flex items-center gap-2">
                        <Meter value={s.progress_pct} label={t("progress")} />
                        <span>{fmt.pct(s.progress_pct)}</span>
                      </div>
                      <div className="text-xs text-slate-500">{t("itemsDone", { done: s.completed_items, total: s.required_items })}</div>
                    </Td>
                    <Td>{pct(s.avg_score_pct)}</Td>
                    <Td>{pct(s.attendance_pct)}</Td>
                    <Td>{s.missing}</Td>
                    <Td>{s.last_activity_at ? fmt.dateTime(s.last_activity_at) : t("never")}</Td>
                    <Td>
                      {s.attention.length ? (
                        <div className="flex flex-wrap gap-1">
                          {s.attention.map((r) => <Badge key={r} tone="red">{t(`reasons.${r}`)}</Badge>)}
                        </div>
                      ) : (
                        <Badge tone="green">{t("onTrack")}</Badge>
                      )}
                    </Td>
                  </tr>
                ))}
              </Table>
            </Card>
          </div>
        );
      }}
    </Query>
  );
}
