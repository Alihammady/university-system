"use client";

import { useQuery } from "@tanstack/react-query";
import { useFormatter, useTranslations } from "next-intl";
import { Card, PageHeader, Query, Stat, Table, Td } from "@/components/ui";
import { Link } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { useFmt } from "@/lib/format";
import { can, useMe } from "@/lib/session";

type Summary = { students: number; instructors: number; courses: number; active_sections: number; pending_approvals: number; open_requests: number; open_risk_alerts: number | null; sections_awaiting_publication: number; active_semester: string | null };

type Analytics = {
  totals: {
    active_students: number;
    active_offerings: number;
    active_enrollments: number;
    users_active_7d: number;
    published_modules: number;
    content_items: number;
    question_banks: number;
    forum_posts_7d: number;
    completions_7d: number;
  };
  weekly: { week: string; submissions: number; completions: number; posts: number }[];
  top_offerings: { section_id: string; course_code: string; section_code: string; course_title_en: string; course_title_ar: string | null; students: number; modules: number; activity_14d: number }[];
};

const TOTALS = ["active_students", "active_offerings", "active_enrollments", "users_active_7d", "published_modules", "content_items", "question_banks", "forum_posts_7d", "completions_7d"] as const;
// Categorical slots 1-3 of the validated reference palette (blue, orange, aqua).
const SERIES = [
  { key: "submissions", color: "#257de0" },
  { key: "completions", color: "#f47230" },
  { key: "posts", color: "#00b894" },
] as const;

export default function AdminOverview() {
  const t = useTranslations("admin.overview");
  const tr = useTranslations("roles");
  const fmt = useFmt();
  const me = useMe();
  const summary = useQuery({ queryKey: ["summary"], queryFn: () => api<Summary>("/admin/summary") });
  return (
    <div className="space-y-6">
      <PageHeader dashboard scene="globe" title={t("title", { name: fmt.name(me.data?.full_name_en, me.data?.full_name_ar) })} subtitle={me.data?.roles.map((r) => tr(r)).join(" · ")} />
      <Query query={summary}>
        {(s) => (
          <>
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <Stat label={t("activeSemester")} value={s.active_semester ?? "—"} />
              <Stat label={t("students")} value={fmt.number(s.students, 0)} />
              <Stat label={t("instructors")} value={fmt.number(s.instructors, 0)} />
              <Stat label={t("activeSections")} value={fmt.number(s.active_sections, 0)} />
            </div>
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <Link href="/admin/approvals"><Stat label={t("pendingApprovals")} value={s.pending_approvals} tone={s.pending_approvals ? "red" : undefined} /></Link>
              {can(me.data, "request:read_assigned") && <Link href="/admin/requests"><Stat label={t("openRequests")} value={s.open_requests} /></Link>}
              {can(me.data, "grade:publish") && <Link href="/admin/grades"><Stat label={t("awaitingPublication")} value={s.sections_awaiting_publication} /></Link>}
              {s.open_risk_alerts !== null && <Link href="/admin/risk"><Stat label={t("riskAlerts")} value={s.open_risk_alerts} tone={s.open_risk_alerts ? "red" : undefined} /></Link>}
            </div>
          </>
        )}
      </Query>
      <LmsAnalytics />
      <Card title={t("aiTitle")}>
        <p className="text-sm text-slate-600">{t("aiNote")}</p>
      </Card>
    </div>
  );
}

function LmsAnalytics() {
  const t = useTranslations("platform.analytics");
  const fmt = useFmt();
  const format = useFormatter();
  const analytics = useQuery({
    queryKey: ["admin-analytics"],
    queryFn: () => api<Analytics>("/admin/analytics"),
    retry: (count, error) => !(error instanceof ApiError && error.status === 403) && count < 2,
  });
  // Without analytics:read (or outside staff roles) the section is simply not shown.
  if (analytics.error instanceof ApiError && analytics.error.status === 403) return null;
  const weekLabel = (week: string) => format.dateTime(new Date(`${week}T12:00:00Z`), { month: "short", day: "numeric", timeZone: "UTC" });
  return (
    <section className="space-y-4" aria-labelledby="lms-analytics">
      <h2 id="lms-analytics" className="text-lg font-semibold text-slate-900">{t("title")}</h2>
      <Query query={analytics}>
        {(a) => {
          const max = Math.max(1, ...a.weekly.flatMap((w) => SERIES.map((s) => w[s.key])));
          return (
            <>
              <div className="grid gap-4 sm:grid-cols-3 lg:grid-cols-5">
                {TOTALS.map((key) => <Stat key={key} label={t(`totals.${key}`)} value={fmt.number(a.totals[key], 0)} />)}
              </div>
              <Card title={t("weeklyTitle")}>
                <ul className="mb-4 flex flex-wrap gap-4 text-xs text-slate-700" aria-label={t("legend")}>
                  {SERIES.map((s) => (
                    <li key={s.key} className="flex items-center gap-1.5">
                      <span className="h-2.5 w-2.5 rounded-sm" style={{ backgroundColor: s.color }} aria-hidden />
                      {t(`series.${s.key}`)}
                    </li>
                  ))}
                </ul>
                <div className="flex h-48 items-end gap-3 border-b border-slate-300" role="img" aria-label={t("weeklyAria")}>
                  {a.weekly.map((w) => (
                    <div key={w.week} className="flex h-full flex-1 items-end justify-center gap-0.5">
                      {SERIES.map((s) => (
                        <div
                          key={s.key}
                          title={`${weekLabel(w.week)} · ${t(`series.${s.key}`)}: ${fmt.number(w[s.key], 0)}`}
                          className="w-full max-w-4 rounded-t opacity-90 hover:opacity-100"
                          style={{ height: `${(w[s.key] / max) * 100}%`, minHeight: w[s.key] ? 2 : 0, backgroundColor: s.color }}
                        />
                      ))}
                    </div>
                  ))}
                </div>
                <div className="mt-1 flex gap-3 text-[11px] text-slate-500">
                  {a.weekly.map((w) => <div key={w.week} className="flex-1 text-center">{weekLabel(w.week)}</div>)}
                </div>
                <details className="mt-4 text-sm">
                  <summary className="cursor-pointer text-brand-700">{t("showTable")}</summary>
                  <div className="mt-2">
                    <Table head={[t("week"), ...SERIES.map((s) => t(`series.${s.key}`))]}>
                      {a.weekly.map((w) => (
                        <tr key={w.week}>
                          <Td>{weekLabel(w.week)}</Td>
                          {SERIES.map((s) => <Td key={s.key}>{fmt.number(w[s.key], 0)}</Td>)}
                        </tr>
                      ))}
                    </Table>
                  </div>
                </details>
              </Card>
              <Card title={t("topTitle")}>
                <Table head={[t("course"), t("students"), t("modules"), t("activity")]} empty={!a.top_offerings.length}>
                  {a.top_offerings.map((o) => (
                    <tr key={o.section_id}>
                      <Td>
                        <span className="font-medium">{o.course_code}</span> <span className="text-slate-500">({o.section_code})</span>
                        <div className="text-xs text-slate-600">{fmt.name(o.course_title_en, o.course_title_ar)}</div>
                      </Td>
                      <Td>{fmt.number(o.students, 0)}</Td>
                      <Td>{fmt.number(o.modules, 0)}</Td>
                      <Td>{fmt.number(o.activity_14d, 0)}</Td>
                    </tr>
                  ))}
                </Table>
              </Card>
            </>
          );
        }}
      </Query>
    </section>
  );
}
