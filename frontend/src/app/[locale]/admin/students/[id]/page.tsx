"use client";

import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useParams } from "next/navigation";
import { CourseName, StatusBadge } from "@/components/academic";
import { Card, Notice, PageHeader, Query, Stat, Table, Td } from "@/components/ui";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";

type Record_ = {
  profile: { full_name_en: string; full_name_ar: string | null; email: string; student_number: string; standing: string; program_name_en: string | null; program_name_ar: string | null };
  cumulative_gpa: string | null;
  transcript: { semester_code: string; course_code: string; title_en: string; title_ar: string | null; credits: number; letter: string; numeric_score: string | null }[];
  current: { course_code: string; title_en: string; title_ar: string | null; section_code: string; absence_pct: string | null }[];
  holds: { id: string; type: string; reason: string }[];
  risk: { risk_level: string; risk_score: string; course_code: string | null; computed_at: string }[];
};

export default function StudentRecord() {
  const { id } = useParams<{ id: string }>();
  const t = useTranslations("admin.record");
  const fmt = useFmt();
  const record = useQuery({ queryKey: ["student-record", id], queryFn: () => api<Record_>(`/students/${id}`) });
  return (
    <div className="space-y-6">
      <Link href="/admin/students" className="text-sm text-brand-700">← {t("back")}</Link>
      <Query query={record}>
        {(r) => (
          <>
            <PageHeader title={fmt.name(r.profile.full_name_en, r.profile.full_name_ar)} subtitle={`${r.profile.student_number} · ${fmt.name(r.profile.program_name_en, r.profile.program_name_ar)} · ${r.profile.email}`} />
            {r.holds.length > 0 && <Notice tone="amber">{t("holds")}: {r.holds.map((h) => h.reason).join(" · ")}</Notice>}
            <div className="grid gap-4 sm:grid-cols-3">
              <Stat label={t("gpa")} value={fmt.number(r.cumulative_gpa)} />
              <Stat label={t("currentCourses")} value={r.current.length} />
              <Stat label={t("completed")} value={r.transcript.length} />
            </div>
            <Card title={t("current")}>
              <Table head={[t("course"), t("section"), t("absence")]} empty={!r.current.length}>
                {r.current.map((c) => (
                  <tr key={c.course_code}>
                    <Td><CourseName code={c.course_code} en={c.title_en} ar={c.title_ar} /></Td>
                    <Td>{c.section_code}</Td>
                    <Td>{c.absence_pct === null ? "—" : fmt.pct(c.absence_pct)}</Td>
                  </tr>
                ))}
              </Table>
            </Card>
            {r.risk.length > 0 && (
              <Card title={t("risk")}>
                <Table head={[t("course"), t("level"), t("computed")]}>
                  {r.risk.map((p, i) => (
                    <tr key={i}>
                      <Td><span dir="ltr">{p.course_code ?? "—"}</span></Td>
                      <Td><StatusBadge status={p.risk_level} /> {fmt.number(p.risk_score)}</Td>
                      <Td>{fmt.dateTime(p.computed_at)}</Td>
                    </tr>
                  ))}
                </Table>
              </Card>
            )}
            <Card title={t("transcript")}>
              <Table head={[t("semester"), t("course"), t("credits"), t("score"), t("letter")]} empty={!r.transcript.length}>
                {r.transcript.map((c, i) => (
                  <tr key={i}>
                    <Td>{c.semester_code}</Td>
                    <Td><CourseName code={c.course_code} en={c.title_en} ar={c.title_ar} /></Td>
                    <Td>{c.credits}</Td>
                    <Td>{fmt.number(c.numeric_score)}</Td>
                    <Td><strong>{c.letter}</strong></Td>
                  </tr>
                ))}
              </Table>
            </Card>
          </>
        )}
      </Query>
    </div>
  );
}
