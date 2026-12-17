"use client";

import { useTranslations } from "next-intl";
import { useFmt } from "@/lib/format";
import type { Meeting } from "@/lib/types";
import { Badge, type Tone } from "./ui";

export function Meetings({ meetings }: { meetings: Meeting[] | null }) {
  const t = useTranslations("weekday");
  const fmt = useFmt();
  if (!meetings?.length) return <span>—</span>;
  return (
    <span className="whitespace-nowrap">
      {meetings.map((m, i) => (
        <span key={i} className="block">
          {t(String(m.weekday))} {fmt.time(m.start_time)}–{fmt.time(m.end_time)} {m.room && <span className="text-slate-500">· {m.room}</span>}
        </span>
      ))}
    </span>
  );
}

const STATUS_TONES: Record<string, Tone> = {
  enrolled: "green", completed: "green", approved: "green", published: "green", graded: "green", present: "green",
  clean: "green", active: "green", applied: "green", closed: "gray", open: "blue", submitted: "blue", in_review: "blue",
  pending: "amber", needs_information: "amber", draft: "gray", acknowledged: "amber", late: "amber", waitlisted: "amber",
  rejected: "red", withdrawn: "red", dropped: "gray", absent: "red", expired: "gray", deactivated: "red",
  superseded: "gray", excused: "gray", high: "red", medium: "amber", low: "green", planned: "gray",
};

export function StatusBadge({ status }: { status: string | null | undefined }) {
  const t = useTranslations("status");
  if (!status) return <span>—</span>;
  return <Badge tone={STATUS_TONES[status] ?? "gray"}>{t.has(status) ? t(status) : status}</Badge>;
}

export function CourseName({ code, en, ar }: { code: string; en?: string | null; ar?: string | null }) {
  const fmt = useFmt();
  return (
    <span>
      <span className="font-medium" dir="ltr">{code}</span> <span className="text-slate-600">{fmt.name(en, ar)}</span>
    </span>
  );
}
