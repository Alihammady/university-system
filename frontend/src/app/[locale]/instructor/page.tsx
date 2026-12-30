"use client";

import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { Meetings } from "@/components/academic";
import { Badge, Card, PageHeader, Query } from "@/components/ui";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";
import { can, useMe } from "@/lib/session";
import type { Items, Section } from "@/lib/types";

type MyCourse = { section_id: string; teaching: boolean; module_count: number; next_due_at: string | null };

export default function InstructorHome() {
  const t = useTranslations("instructor.home");
  const th = useTranslations("teach.home");
  const fmt = useFmt();
  const me = useMe();
  const sections = useQuery({ queryKey: ["teaching"], queryFn: () => api<Items<Section>>("/me/teaching") });
  // LMS figures per offering; the list still renders if this call fails.
  const courses = useQuery({ queryKey: ["my-courses"], queryFn: () => api<Items<MyCourse>>("/me/courses") });
  const byId = new Map((courses.data?.items ?? []).map((c) => [c.section_id, c]));
  return (
    <div>
      <PageHeader
        dashboard
        scene="books"
        title={t("title", { name: fmt.name(me.data?.full_name_en, me.data?.full_name_ar) })}
        subtitle={th("subtitle")}
        actions={
          can(me.data, "question_bank:write") && (
            <Link href="/instructor/banks" className="rounded-md border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50">
              {th("banks")}
            </Link>
          )
        }
      />
      <h2 className="mb-3 text-lg font-semibold text-slate-900">{th("myCourses")}</h2>
      <Query query={sections}>
        {(data) =>
          data.items.length ? (
            <div className="grid gap-4 md:grid-cols-2">
              {data.items.map((s) => {
                const lms = byId.get(s.id);
                return (
                  <Card key={s.id} className="teaching-tile" title={<span dir="ltr">{s.course_code}-{s.section_code}</span>}>
                    <p className="font-medium">{fmt.name(s.title_en, s.title_ar)}</p>
                    <p className="mt-1 text-sm text-slate-600">{t("enrolled", { n: s.enrolled_count, capacity: s.capacity })} · {s.semester_code}</p>
                    <div className="mt-2 flex flex-wrap gap-2">
                      <Badge tone="blue">{th("students", { n: s.enrolled_count })}</Badge>
                      {lms && <Badge tone={lms.module_count ? "green" : "gray"}>{th("modules", { n: lms.module_count })}</Badge>}
                      {lms?.next_due_at && <Badge tone="amber">{th("nextDue", { date: fmt.dateTime(lms.next_due_at) })}</Badge>}
                    </div>
                    <div className="mt-2 text-sm text-slate-600"><Meetings meetings={s.meetings} /></div>
                    <div className="mt-3 flex flex-wrap gap-2">
                      <Link href={`/instructor/sections/${s.id}`} className="inline-block rounded-md bg-brand-600 px-3 py-2 text-sm font-medium text-white hover:bg-brand-700">
                        {t("open")}
                      </Link>
                      <Link href={`/instructor/sections/${s.id}?tab=content`} className="inline-block rounded-md border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50">
                        {th("content")}
                      </Link>
                      <Link href={`/instructor/sections/${s.id}?tab=analytics`} className="inline-block rounded-md px-3 py-2 text-sm font-medium text-brand-700 hover:bg-brand-50">
                        {th("analytics")}
                      </Link>
                    </div>
                  </Card>
                );
              })}
            </div>
          ) : (
            <Card><p className="text-sm text-slate-500">{t("none")}</p></Card>
          )
        }
      </Query>
    </div>
  );
}
