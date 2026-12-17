"use client";

import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { CourseName, Meetings, StatusBadge } from "@/components/academic";
import { Card, PageHeader, Query, Stat, Table, Td } from "@/components/ui";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";
import { useMe } from "@/lib/session";
import type { Items, Section } from "@/lib/types";

type Grades = { cumulative_gpa: string | null; earned_credits: number };
type Assessment = { id: string; title: string; type: string; due_at: string | null; course_code: string; submission_status: string | null };
type Announcement = { id: string; title_en: string | null; title_ar: string | null; body_en: string | null; body_ar: string | null; published_at: string; course_code: string | null };
type Attendance = { section_id: string; course_code: string; absence_pct: number; warning: boolean };
type Recommendation = { id: string; course_code: string; title_en: string; title_ar: string | null; credits: number; semester_code: string };

export default function StudentDashboard() {
  const t = useTranslations("student.dashboard");
  const fmt = useFmt();
  const me = useMe();
  const grades = useQuery({ queryKey: ["grades"], queryFn: () => api<Grades>("/me/grades") });
  const schedule = useQuery({ queryKey: ["schedule"], queryFn: () => api<Items<Section>>("/me/schedule") });
  const assessments = useQuery({ queryKey: ["assessments"], queryFn: () => api<Items<Assessment>>("/me/assessments") });
  const announcements = useQuery({ queryKey: ["announcements"], queryFn: () => api<Items<Announcement>>("/me/announcements") });
  const attendance = useQuery({ queryKey: ["attendance"], queryFn: () => api<Items<Attendance>>("/me/attendance") });
  const recs = useQuery({ queryKey: ["recommendations"], queryFn: () => api<Items<Recommendation>>("/me/recommendations") });
  const upcoming = (assessments.data?.items ?? []).filter((a) => !a.submission_status && a.due_at && new Date(a.due_at) > new Date()).slice(0, 5);
  const warnings = (attendance.data?.items ?? []).filter((a) => a.warning);

  return (
    <div className="space-y-6">
      <PageHeader title={t("welcome", { name: fmt.name(me.data?.full_name_en, me.data?.full_name_ar) })} subtitle={t("subtitle")} />
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label={t("gpa")} value={fmt.number(grades.data?.cumulative_gpa)} />
        <Stat label={t("credits")} value={grades.data?.earned_credits ?? "—"} />
        <Stat label={t("currentCourses")} value={schedule.data?.items.length ?? "—"} />
        <Stat label={t("attendanceWarnings")} value={warnings.length} tone={warnings.length ? "red" : undefined} />
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <Card title={t("todo")} actions={<Link className="text-sm text-brand-700" href="/student/assessments">{t("viewAll")}</Link>}>
          <Query query={assessments}>
            {() =>
              upcoming.length ? (
                <ul className="divide-y divide-slate-100">
                  {upcoming.map((a) => (
                    <li key={a.id} className="flex items-center justify-between gap-2 py-2 text-sm">
                      <Link href={`/student/assessments/${a.id}`} className="font-medium text-brand-700">
                        {a.course_code} · {a.title}
                      </Link>
                      <span className="text-slate-600">{fmt.dateTime(a.due_at)}</span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-slate-500">{t("nothingDue")}</p>
              )
            }
          </Query>
        </Card>
        <Card title={t("announcements")}>
          <Query query={announcements}>
            {(data) =>
              data.items.length ? (
                <ul className="space-y-3">
                  {data.items.slice(0, 4).map((a) => (
                    <li key={a.id} className="text-sm">
                      <div className="font-medium">
                        {a.course_code && <span dir="ltr">{a.course_code} · </span>}
                        {fmt.name(a.title_en, a.title_ar)}
                      </div>
                      <div className="text-slate-600">{fmt.name(a.body_en, a.body_ar)}</div>
                      <div className="text-xs text-slate-400">{fmt.dateTime(a.published_at)}</div>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-slate-500">{t("noAnnouncements")}</p>
              )
            }
          </Query>
        </Card>
      </div>
      <Card title={t("thisSemester")}>
        <Query query={schedule}>
          {(data) => (
            <Table head={[t("course"), t("section"), t("instructor"), t("meetings"), t("status")]} empty={!data.items.length}>
              {data.items.map((s) => (
                <tr key={s.id}>
                  <Td><CourseName code={s.course_code} en={s.title_en} ar={s.title_ar} /></Td>
                  <Td>{s.section_code}</Td>
                  <Td>{s.instructor_names ?? "—"}</Td>
                  <Td><Meetings meetings={s.meetings} /></Td>
                  <Td><StatusBadge status="enrolled" /></Td>
                </tr>
              ))}
            </Table>
          )}
        </Query>
      </Card>
      {!!recs.data?.items.length && (
        <Card title={t("recommended")}>
          <p className="mb-3 text-xs text-amber-800">{t("recommendedNote")}</p>
          <ul className="grid gap-2 sm:grid-cols-2">
            {recs.data.items.map((r) => (
              <li key={r.id} className="rounded-md border border-slate-200 p-3 text-sm">
                <CourseName code={r.course_code} en={r.title_en} ar={r.title_ar} />
                <div className="text-xs text-slate-500">{r.semester_code} · {t("creditsN", { n: r.credits })}</div>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}
