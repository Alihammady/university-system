"use client";

// Academic calendar: a month grid (weeks start on Monday) with academic events, assessment open
// and due dates and module unlocks of the user's courses, plus an agenda list. Days are computed
// in the university time zone so the grid and the times shown always agree.

import { useQuery } from "@tanstack/react-query";
import { useFormatter, useTimeZone, useTranslations } from "next-intl";
import { useMemo, useState } from "react";
import { Badge, Button, Card, ErrorBox, PageHeader, Query } from "@/components/ui";
import { Link, usePathname } from "@/i18n/routing";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";

type Kind = "event" | "assessment_due" | "assessment_opens" | "module_unlock";
type Item = {
  kind: Kind;
  subtype: string | null;
  title: string;
  at: string;
  section_id: string | null;
  course_code: string | null;
  target_id: string | null;
  all_day: boolean;
};

const KIND_STYLE: Record<Kind, { chip: string; dot: string }> = {
  event: { chip: "bg-amber-100 text-amber-900", dot: "bg-amber-500" },
  assessment_due: { chip: "bg-red-100 text-red-800", dot: "bg-red-500" },
  assessment_opens: { chip: "bg-emerald-100 text-emerald-800", dot: "bg-emerald-500" },
  module_unlock: { chip: "bg-brand-100 text-brand-700", dot: "bg-brand-500" },
};
const KINDS = Object.keys(KIND_STYLE) as Kind[];
const EVENT_TYPES = ["classes_start", "add_drop_end", "withdraw_deadline", "classes_end", "exams_start", "exams_end", "grades_due", "holiday"];
const ASSESSMENT_TYPES = ["assignment", "quiz", "exam"];
const DAY_MS = 86_400_000;

// Calendar days are UTC midnights; "YYYY-MM-DD" keys identify them.
const keyOf = (day: Date) => day.toISOString().slice(0, 10);
const addDays = (day: Date, days: number) => new Date(day.getTime() + days * DAY_MS);
const fromKey = (key: string) => new Date(`${key}T00:00:00Z`);

function zoneKey(value: Date, timeZone: string) {
  // en-CA formats dates as YYYY-MM-DD.
  return new Intl.DateTimeFormat("en-CA", { timeZone, year: "numeric", month: "2-digit", day: "2-digit" }).format(value);
}

export function CalendarPage() {
  const t = useTranslations("platform.calendar");
  const ts = useTranslations("status");
  const format = useFormatter();
  const fmt = useFmt();
  const timeZone = useTimeZone() ?? "UTC";
  const pathname = usePathname();
  const portal = pathname.split("/")[1];
  const today = zoneKey(new Date(), timeZone);
  const [month, setMonth] = useState(() => today.slice(0, 7)); // YYYY-MM
  const [selected, setSelected] = useState<string | null>(null);

  const grid = useMemo(() => {
    const first = fromKey(`${month}-01`);
    const offset = (first.getUTCDay() + 6) % 7; // Monday = 0
    const start = addDays(first, -offset);
    const next = new Date(Date.UTC(first.getUTCFullYear(), first.getUTCMonth() + 1, 1));
    const weeks = Math.ceil((offset + (next.getTime() - first.getTime()) / DAY_MS) / 7);
    return { first, start, end: addDays(start, weeks * 7), days: Array.from({ length: weeks * 7 }, (_, i) => addDays(start, i)) };
  }, [month]);

  // Widen the query by a day on each side: the grid is in the university time zone.
  const calendar = useQuery({
    queryKey: ["calendar", month],
    queryFn: () =>
      api<{ items: Item[] }>("/me/calendar", {
        query: { start: addDays(grid.start, -1).toISOString(), end: addDays(grid.end, 1).toISOString() },
      }),
  });

  const byDay = useMemo(() => {
    const map = new Map<string, Item[]>();
    for (const item of calendar.data?.items ?? []) {
      const key = item.all_day ? item.at.slice(0, 10) : zoneKey(new Date(item.at), timeZone);
      map.set(key, [...(map.get(key) ?? []), item]);
    }
    return map;
  }, [calendar.data, timeZone]);

  const shiftMonth = (delta: number) => {
    const d = new Date(Date.UTC(grid.first.getUTCFullYear(), grid.first.getUTCMonth() + delta, 1));
    setMonth(keyOf(d).slice(0, 7));
    setSelected(null);
  };
  const goToday = () => {
    setMonth(today.slice(0, 7));
    setSelected(today);
  };

  const label = (item: Item) => (item.kind === "event" ? (item.subtype && EVENT_TYPES.includes(item.subtype) ? t(`eventType.${item.subtype}`) : item.title) : item.title);
  const href = (item: Item): string | null => {
    if (item.kind === "event") return null;
    if (portal === "student" && item.kind !== "module_unlock" && item.target_id) return `/student/assessments/${item.target_id}`;
    if (portal === "instructor" && item.section_id) return `/instructor/sections/${item.section_id}`;
    return null;
  };
  const time = (item: Item) => (item.all_day ? t("allDay") : format.dateTime(new Date(item.at), { timeStyle: "short" }));
  const monthTitle = format.dateTime(new Date(`${month}-15T12:00:00Z`), { month: "long", year: "numeric", timeZone: "UTC" });
  const weekdays = Array.from({ length: 7 }, (_, i) => format.dateTime(new Date(Date.UTC(2024, 0, 1 + i, 12)), { weekday: "short", timeZone: "UTC" }));

  const agendaDays = selected ? [selected] : [...byDay.keys()].filter((k) => k.startsWith(month)).sort();

  return (
    <div className="space-y-4">
      <PageHeader title={t("title")} subtitle={t("subtitle")} />
      <Card
        title={<span aria-live="polite">{monthTitle}</span>}
        actions={
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" onClick={() => shiftMonth(-1)}>{t("previous")}</Button>
            <Button variant="secondary" onClick={goToday}>{t("today")}</Button>
            <Button variant="secondary" onClick={() => shiftMonth(1)}>{t("next")}</Button>
          </div>
        }
      >
        <ul className="mb-3 flex flex-wrap gap-3 text-xs text-slate-600" aria-label={t("legend")}>
          {KINDS.map((kind) => (
            <li key={kind} className="flex items-center gap-1.5">
              <span className={`h-2.5 w-2.5 rounded-full ${KIND_STYLE[kind].dot}`} aria-hidden />
              {t(`kind.${kind}`)}
            </li>
          ))}
        </ul>
        {calendar.error ? (
          <ErrorBox error={calendar.error} />
        ) : (
          <div className="overflow-x-auto">
            <div className="grid min-w-[640px] grid-cols-7 border-s border-t border-slate-200 text-sm">
              {weekdays.map((day) => (
                <div key={day} aria-hidden className="border-b border-e border-slate-200 bg-slate-50 px-2 py-1 text-xs font-medium text-slate-600">
                  {day}
                </div>
              ))}
              {grid.days.map((day) => {
                const key = keyOf(day);
                const items = byDay.get(key) ?? [];
                const inMonth = key.startsWith(month);
                const isToday = key === today;
                const isSelected = key === selected;
                return (
                  <button
                    key={key}
                    type="button"
                    aria-pressed={isSelected}
                    aria-label={`${format.dateTime(day, { dateStyle: "full", timeZone: "UTC" })}${items.length ? ` — ${t("itemCount", { count: items.length })}` : ""}`}
                    onClick={() => setSelected(isSelected ? null : key)}
                    className={`flex min-h-24 flex-col gap-1 border-b border-e border-slate-200 p-1.5 text-start align-top hover:bg-slate-50 ${inMonth ? "bg-white" : "bg-slate-50 text-slate-400"} ${isSelected ? "ring-2 ring-inset ring-brand-500" : ""}`}
                  >
                    <span className={`inline-flex h-6 w-6 items-center justify-center rounded-full text-xs ${isToday ? "bg-brand-600 font-semibold text-white" : ""}`}>
                      {fmt.number(day.getUTCDate(), 0)}
                    </span>
                    {items.slice(0, 3).map((item, index) => (
                      <span key={index} className={`block truncate rounded px-1 py-0.5 text-[11px] leading-tight ${KIND_STYLE[item.kind].chip}`}>
                        {item.course_code ? `${item.course_code} · ` : ""}
                        {label(item)}
                      </span>
                    ))}
                    {items.length > 3 && <span className="text-[11px] text-slate-500">{t("more", { count: items.length - 3 })}</span>}
                  </button>
                );
              })}
            </div>
          </div>
        )}
      </Card>
      <Card
        title={selected ? t("agendaDay", { date: format.dateTime(fromKey(selected), { dateStyle: "full", timeZone: "UTC" }) }) : t("agendaMonth", { month: monthTitle })}
        actions={selected ? <Button variant="ghost" onClick={() => setSelected(null)}>{t("showMonth")}</Button> : undefined}
      >
        <Query query={calendar}>
          {() =>
            agendaDays.every((k) => !(byDay.get(k) ?? []).length) ? (
              <p className="py-6 text-center text-sm text-slate-500">{t("nothing")}</p>
            ) : (
              <div className="space-y-4">
                {agendaDays.map((key) => (
                  <section key={key}>
                    {!selected && <h3 className="mb-2 text-sm font-semibold text-slate-700">{format.dateTime(fromKey(key), { dateStyle: "full", timeZone: "UTC" })}</h3>}
                    <ul className="divide-y divide-slate-100">
                      {(byDay.get(key) ?? []).map((item, index) => {
                        const link = href(item);
                        return (
                          <li key={index} className="flex flex-wrap items-center gap-3 py-2 text-sm">
                            <span className="w-20 shrink-0 text-xs text-slate-500">{time(item)}</span>
                            <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${KIND_STYLE[item.kind].chip}`}>{t(`kind.${item.kind}`)}</span>
                            {item.course_code && <Badge>{item.course_code}</Badge>}
                            {link ? (
                              <Link href={link} className="font-medium text-brand-700 underline">{label(item)}</Link>
                            ) : (
                              <span className="font-medium text-slate-900">{label(item)}</span>
                            )}
                            {item.kind !== "event" && item.subtype && <span className="text-xs text-slate-500">{ASSESSMENT_TYPES.includes(item.subtype) ? ts(item.subtype) : item.subtype}</span>}
                          </li>
                        );
                      })}
                    </ul>
                  </section>
                ))}
              </div>
            )
          }
        </Query>
      </Card>
    </div>
  );
}
