"use client";

import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { Card, Input, PageHeader, Query, Table, Td } from "@/components/ui";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";
import type { Items } from "@/lib/types";

type Student = { id: string; full_name_en: string; full_name_ar: string | null; email: string; student_number: string; standing: string; program_code: string | null };

export default function StudentsPage() {
  const t = useTranslations("admin.students");
  const fmt = useFmt();
  const [q, setQ] = useState("");
  const list = useQuery({ queryKey: ["students", q], queryFn: () => api<Items<Student>>("/students", { query: { q } }) });
  return (
    <div>
      <PageHeader title={t("title")} subtitle={t("subtitle")} />
      <Card>
        <Input className="mb-4 max-w-md" placeholder={t("search")} value={q} onChange={(e) => setQ(e.target.value)} />
        <Query query={list}>
          {(data) => (
            <Table head={[t("name"), t("number"), t("program"), t("email")]} empty={!data.items.length}>
              {data.items.map((s) => (
                <tr key={s.id}>
                  <Td><Link className="text-brand-700" href={`/admin/students/${s.id}`}>{fmt.name(s.full_name_en, s.full_name_ar)}</Link></Td>
                  <Td><span dir="ltr">{s.student_number}</span></Td>
                  <Td>{s.program_code}</Td>
                  <Td><span dir="ltr">{s.email}</span></Td>
                </tr>
              ))}
            </Table>
          )}
        </Query>
      </Card>
    </div>
  );
}
