"use client";

import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { CourseName } from "@/components/academic";
import { CourseCard, useMyCourses } from "@/components/content";
import { Badge, Card, PageHeader, Query, Stat } from "@/components/ui";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";
import { useMe } from "@/lib/session";
import type { Items } from "@/lib/types";

type Grades = { cumulative_gpa: string | null; earned_credits: number };
type Assessment = { id: string; section_id: string; title: string; type: string; due_at: string | null; course_code: string; submission_status: string | null };
type Announcement = { id: string; section_id: string | null; title_en: string | null; title_ar: string | null; body_en: string | null; body_ar: string | null; published_at: string; course_code: string | null };
type Attendance = { section_id: string; course_code: string; absence_pct: number; warning: boolean };
type Recommendation = { id: string; course_code: string; title_en: string; title_ar: string | null; credits: number; semester_code: string };

const DAY = 86_400_000;

export default function StudentDashboard() {
  const t = useTranslations("student.dashboard");
  const tl = useTranslations("learn.dashboard");
  const ts = useTranslations("status");
  const fmt = useFmt();
  const me = useMe();
  const grades = useQuery({ queryKey: ["grades"], queryFn: () => api<Grades>("/me/grades") });
  const courses = useMyCourses();
  const assessments = useQuery({ queryKey: ["assessments"], queryFn: () => api<Items<Assessment>>("/me/assessments") });
  const announcements = useQuery({ queryKey: ["announcements"], queryFn: () => api<Items<Announcement>>("/me/announcements") });
  const attendance = useQuery({ queryKey: ["attendance"], queryFn: () => api<Items<Attendance>>("/me/attendance") });
  const recs = useQuery({ queryKey: ["recommendations"], queryFn: () => api<Items<Recommendation>>("/me/recommendations") });
  const now = Date.now();
  const pending = (assessments.data?.items ?? []).filter(
    (a) => (!a.submission_status || a.submission_status === "in_progress") && a.due_at && new Date(a.due_at).getTime() > now,
  );
  const upcoming = pending.slice(0, 6);
  const dueThisWeek = pending.filter((a) => new Date(a.due_at!).getTime() - now < 7 * DAY).length;
  const warnings = (attendance.data?.items ?? []).filter((a) => a.warning);
  const myCourses = (courses.data?.items ?? []).filter((c) => !c.teaching);
  const avgProgress = myCourses.length ? myCourses.reduce((sum, c) => sum + (c.progress_pct ?? 0), 0) / myCourses.length : null;

  return (
    <div className="space-y-6">
      <PageHeader dashboard scene="cap" title={t("welcome", { name: fmt.name(me.data?.full_name_en, me.data?.full_name_ar) })} subtitle={tl("subtitle")} />
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label={t("gpa")} value={fmt.number(grades.data?.cumulative_gpa)} hint={`${t("credits")}: ${grades.data?.earned_credits ?? "—"}`} />
        <Stat label={tl("averageProgress")} value={avgProgress === null ? "—" : fmt.pct(avgProgress)} hint={tl("coursesN", { n: myCourses.length })} />
        <Stat label={tl("dueThisWeek")} value={assessments.data ? dueThisWeek : "—"} tone={dueThisWeek ? "red" : undefined} />
        <Stat label={t("attendanceWarnings")} value={warnings.length} tone={warnings.length ? "red" : undefined} />
      </div>

      <Card title={tl("myCourses")} actions={<Link className="text-sm text-brand-700" href="/student/courses">{t("viewAll")}</Link>}>
        <Query query={courses}>
          {() =>
            myCourses.length ? (
              <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
                {myCourses.map((c) => (
                  <CourseCard key={c.section_id} course={c} />
                ))}
              </ul>
            ) : (
              <p className="text-sm text-slate-500">{tl("noCourses")}</p>
            )
          }
        </Query>
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title={tl("deadlines")} actions={<Link className="text-sm text-brand-700" href="/student/assessments">{t("viewAll")}</Link>}>
          <Query query={assessments}>
            {() =>
              upcoming.length ? (
                <ul className="divide-y divide-slate-100">
                  {upcoming.map((a) => {
                    const soon = new Date(a.due_at!).getTime() - now < 2 * DAY;
                    return (
                      <li key={a.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
                        <div>
                          <Link href={`/student/assessments/${a.id}`} className="font-medium text-brand-700">
                            <span dir="ltr">{a.course_code}</span> · {a.title}
                          </Link>
                          <span className="ms-2 text-xs text-slate-500">{ts.has(a.type) ? ts(a.type) : a.type}</span>
                          {a.submission_status === "in_progress" && <span className="ms-2"><Badge tone="amber">{ts("in_progress")}</Badge></span>}
                        </div>
                        <span className={soon ? "font-medium text-red-700" : "text-slate-600"}>{fmt.dateTime(a.due_at)}</span>
                      </li>
                    );
                  })}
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
                      <div className="line-clamp-3 whitespace-pre-wrap text-slate-600">{fmt.name(a.body_en, a.body_ar)}</div>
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
