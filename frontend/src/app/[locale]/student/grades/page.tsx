"use client";

import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { Card, PageHeader, Query, Stat, Table, Td } from "@/components/ui";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";

type Course = { course_code: string; title_en: string; title_ar: string | null; credits: number; letter: string; grade_points: string | null; numeric_score: string | null; version: number };
type Grades = {
  cumulative_gpa: string | null;
  earned_credits: number;
  semesters: { semester_code: string; name_en: string; name_ar: string; gpa: string | null; credits: number; courses: Course[] }[];
  current_scores: { course_code: string; name: string; weight: string; score: string }[];
};

export default function GradesPage() {
  const t = useTranslations("student.grades");
  const fmt = useFmt();
  const grades = useQuery({ queryKey: ["grades"], queryFn: () => api<Grades>("/me/grades") });
  return (
    <div className="space-y-6">
      <PageHeader title={t("title")} subtitle={t("subtitle")} />
      <Query query={grades}>
        {(data) => (
          <>
            <div className="grid gap-4 sm:grid-cols-2">
              <Stat label={t("cumulativeGpa")} value={fmt.number(data.cumulative_gpa)} hint={t("gpaHint")} />
              <Stat label={t("earnedCredits")} value={data.earned_credits} />
            </div>
            {data.current_scores.length > 0 && (
              <Card title={t("currentScores")}>
                <Table head={[t("course"), t("item"), t("score")]}>
                  {data.current_scores.map((s, i) => (
                    <tr key={i}>
                      <Td><span dir="ltr">{s.course_code}</span></Td>
                      <Td>{s.name}</Td>
                      <Td>{fmt.number(s.score)} / {fmt.number(s.weight)}</Td>
                    </tr>
                  ))}
                </Table>
              </Card>
            )}
            {[...data.semesters].reverse().map((semester) => (
              <Card key={semester.semester_code} title={fmt.name(semester.name_en, semester.name_ar)} actions={<span className="text-sm text-slate-600">{t("termGpa")}: <strong>{fmt.number(semester.gpa)}</strong></span>}>
                <Table head={[t("course"), t("credits"), t("score"), t("letter"), t("points")]}>
                  {semester.courses.map((c) => (
                    <tr key={c.course_code}>
                      <Td><span className="font-medium" dir="ltr">{c.course_code}</span> <span className="text-slate-600">{fmt.name(c.title_en, c.title_ar)}</span></Td>
                      <Td>{c.credits}</Td>
                      <Td>{fmt.number(c.numeric_score)}</Td>
                      <Td><strong>{c.letter}</strong>{c.version > 1 && <span className="ms-1 text-xs text-amber-700">({t("amended")})</span>}</Td>
                      <Td>{fmt.number(c.grade_points)}</Td>
                    </tr>
                  ))}
                </Table>
              </Card>
            ))}
            {!data.semesters.length && <Card><p className="text-sm text-slate-500">{t("none")}</p></Card>}
          </>
        )}
      </Query>
    </div>
  );
}
