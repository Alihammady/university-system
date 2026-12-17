"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { CourseName } from "@/components/academic";
import { Button, Card, ErrorBox, Notice, PageHeader, Query, Table, Td } from "@/components/ui";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";
import type { Items } from "@/lib/types";

type Row = { section_id: string; course_code: string; title_en: string; title_ar: string | null; section_code: string; semester_code: string; grades: number; average: string; instructor_names: string | null };

export default function GradePublication() {
  const t = useTranslations("admin.grades");
  const fmt = useFmt();
  const client = useQueryClient();
  const list = useQuery({ queryKey: ["submitted-grades"], queryFn: () => api<Items<Row>>("/final-grades/submitted") });
  const publish = useMutation({
    mutationFn: (sectionId: string) => api<{ published: number }>(`/sections/${sectionId}/final-grades/publish`, { method: "POST" }),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["submitted-grades"] });
      client.invalidateQueries({ queryKey: ["summary"] });
    },
  });
  return (
    <div>
      <PageHeader title={t("title")} subtitle={t("subtitle")} />
      {publish.isSuccess && <div className="mb-4"><Notice>{t("published", { n: publish.data.published })}</Notice></div>}
      <ErrorBox error={publish.error} />
      <Card>
        <Query query={list}>
          {(data) => (
            <Table head={[t("course"), t("section"), t("semester"), t("instructor"), t("count"), t("average"), ""]} empty={!data.items.length}>
              {data.items.map((r) => (
                <tr key={r.section_id}>
                  <Td><CourseName code={r.course_code} en={r.title_en} ar={r.title_ar} /></Td>
                  <Td>{r.section_code}</Td>
                  <Td>{r.semester_code}</Td>
                  <Td>{r.instructor_names}</Td>
                  <Td>{r.grades}</Td>
                  <Td>{fmt.number(r.average)}</Td>
                  <Td className="text-end"><Button busy={publish.isPending && publish.variables === r.section_id} onClick={() => publish.mutate(r.section_id)}>{t("publish")}</Button></Td>
                </tr>
              ))}
            </Table>
          )}
        </Query>
      </Card>
    </div>
  );
}
