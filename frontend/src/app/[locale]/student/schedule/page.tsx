"use client";

import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { CourseName } from "@/components/academic";
import { Card, PageHeader, Query } from "@/components/ui";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";
import type { Items, Section } from "@/lib/types";

const DAYS = [1, 2, 3, 4, 5, 6, 7];

export default function SchedulePage() {
  const t = useTranslations("student.schedule");
  const tw = useTranslations("weekday");
  const fmt = useFmt();
  const schedule = useQuery({ queryKey: ["schedule"], queryFn: () => api<Items<Section>>("/me/schedule") });
  return (
    <div>
      <PageHeader title={t("title")} subtitle={t("subtitle")} />
      <Query query={schedule}>
        {(data) => {
          const slots = DAYS.map((day) => ({
            day,
            meetings: data.items
              .flatMap((s) => (s.meetings ?? []).filter((m) => m.weekday === day).map((m) => ({ ...m, section: s })))
              .sort((a, b) => a.start_time.localeCompare(b.start_time)),
          })).filter((d) => d.meetings.length);
          return slots.length ? (
            <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
              {slots.map(({ day, meetings }) => (
                <Card key={day} title={tw(String(day))}>
                  <ul className="space-y-3">
                    {meetings.map((m, i) => (
                      <li key={i} className="rounded-md border-s-4 border-brand-500 bg-brand-50 p-2 text-sm">
                        <div className="font-medium" dir="ltr">{fmt.time(m.start_time)}–{fmt.time(m.end_time)}</div>
                        <CourseName code={m.section.course_code} en={m.section.title_en} ar={m.section.title_ar} />
                        <div className="text-xs text-slate-600">{t("room")}: {m.room ?? "—"} · {m.section.instructor_names}</div>
                      </li>
                    ))}
                  </ul>
                </Card>
              ))}
            </div>
          ) : (
            <Card><p className="text-sm text-slate-500">{t("empty")}</p></Card>
          );
        }}
      </Query>
    </div>
  );
}
