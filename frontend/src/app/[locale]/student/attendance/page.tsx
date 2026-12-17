"use client";

import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { CourseName } from "@/components/academic";
import { Badge, Card, PageHeader, Query, Table, Td } from "@/components/ui";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";
import type { Items } from "@/lib/types";

type Row = { section_id: string; course_code: string; title_en: string; title_ar: string | null; sessions: number; present: number; late: number; absent: number; excused: number; absence_pct: number; warning_pct: string; warning: boolean };

export default function AttendancePage() {
  const t = useTranslations("student.attendance");
  const fmt = useFmt();
  const list = useQuery({ queryKey: ["attendance"], queryFn: () => api<Items<Row>>("/me/attendance") });
  return (
    <div>
      <PageHeader title={t("title")} subtitle={t("subtitle")} />
      <Card>
        <Query query={list}>
          {(data) => (
            <Table head={[t("course"), t("sessions"), t("present"), t("late"), t("absent"), t("excused"), t("absence")]} empty={!data.items.length}>
              {data.items.map((r) => (
                <tr key={r.section_id}>
                  <Td><CourseName code={r.course_code} en={r.title_en} ar={r.title_ar} /></Td>
                  <Td>{r.sessions}</Td>
                  <Td>{r.present}</Td>
                  <Td>{r.late}</Td>
                  <Td>{r.absent}</Td>
                  <Td>{r.excused}</Td>
                  <Td>
                    {fmt.pct(r.absence_pct)}{" "}
                    {r.warning && <Badge tone="red">{t("warning", { pct: fmt.number(r.warning_pct, 0) })}</Badge>}
                  </Td>
                </tr>
              ))}
            </Table>
          )}
        </Query>
      </Card>
    </div>
  );
}
