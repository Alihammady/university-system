"use client";

import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { Card, PageHeader, Query, Stat } from "@/components/ui";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";
import { can, useMe } from "@/lib/session";

type Summary = { students: number; instructors: number; courses: number; active_sections: number; pending_approvals: number; open_requests: number; open_risk_alerts: number | null; sections_awaiting_publication: number; active_semester: string | null };

export default function AdminOverview() {
  const t = useTranslations("admin.overview");
  const tr = useTranslations("roles");
  const fmt = useFmt();
  const me = useMe();
  const summary = useQuery({ queryKey: ["summary"], queryFn: () => api<Summary>("/admin/summary") });
  return (
    <div className="space-y-6">
      <PageHeader title={t("title", { name: fmt.name(me.data?.full_name_en, me.data?.full_name_ar) })} subtitle={me.data?.roles.map((r) => tr(r)).join(" · ")} />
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
      <Card title={t("aiTitle")}>
        <p className="text-sm text-slate-600">{t("aiNote")}</p>
      </Card>
    </div>
  );
}
