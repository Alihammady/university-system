"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";
import { Button, Card, ErrorBox, Field, Input, Modal, PageHeader, Query, Select, Table, Td, Textarea } from "@/components/ui";
import { Link, useRouter } from "@/i18n/routing";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";
import type { Items, Section } from "@/lib/types";

type BankRow = {
  id: string; course_id: string; course_code: string; course_title_en: string; course_title_ar: string | null; title: string;
  description: string | null; owner_user_id: string; owner_name_en: string; owner_name_ar: string | null; updated_at: string; question_count: number;
};

export default function QuestionBanks() {
  const t = useTranslations("teach.banks");
  const fmt = useFmt();
  const router = useRouter();
  const client = useQueryClient();
  const banks = useQuery({ queryKey: ["question-banks", "all"], queryFn: () => api<Items<BankRow>>("/question-banks") });
  const teaching = useQuery({ queryKey: ["teaching"], queryFn: () => api<Items<Section>>("/me/teaching") });
  const courses = useMemo(() => {
    const seen = new Map<string, Section>();
    for (const s of teaching.data?.items ?? []) if (!seen.has(s.course_id)) seen.set(s.course_id, s);
    return [...seen.values()];
  }, [teaching.data]);
  const [filter, setFilter] = useState("");
  const [open, setOpen] = useState(false);
  const [courseId, setCourseId] = useState("");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const create = useMutation({
    mutationFn: () => api<{ id: string }>("/question-banks", { method: "POST", body: { course_id: courseId, title: title.trim(), description: description.trim() || null } }),
    onSuccess: (bank) => {
      client.invalidateQueries({ queryKey: ["question-banks"] });
      router.push(`/instructor/banks/${bank.id}`);
    },
  });
  return (
    <div>
      <Link href="/instructor" className="text-sm text-brand-700">← {t("back")}</Link>
      <PageHeader
        title={t("title")}
        subtitle={t("subtitle")}
        actions={<Button onClick={() => { setOpen(true); setCourseId(courseId || courses[0]?.course_id || ""); }}>{t("new")}</Button>}
      />
      <Card>
        <Query query={banks}>
          {(data) => {
            const codes = [...new Set(data.items.map((b) => b.course_code))];
            const rows = data.items.filter((b) => !filter || b.course_code === filter);
            return (
              <>
                {codes.length > 1 && (
                  <div className="mb-3 max-w-xs">
                    <Field label={t("course")}>
                      <Select value={filter} onChange={(e) => setFilter(e.target.value)}>
                        <option value="">{t("allCourses")}</option>
                        {codes.map((c) => <option key={c} value={c}>{c}</option>)}
                      </Select>
                    </Field>
                  </div>
                )}
                <Table head={[t("course"), t("bankTitle"), t("questions"), t("owner"), t("updated"), ""]} empty={!rows.length}>
                  {rows.map((b) => (
                    <tr key={b.id}>
                      <Td><span className="font-medium" dir="ltr">{b.course_code}</span> <span className="text-slate-600">{fmt.name(b.course_title_en, b.course_title_ar)}</span></Td>
                      <Td>{b.title}{b.description && <div className="line-clamp-2 text-xs text-slate-500">{b.description}</div>}</Td>
                      <Td>{b.question_count}</Td>
                      <Td>{fmt.name(b.owner_name_en, b.owner_name_ar)}</Td>
                      <Td>{fmt.dateTime(b.updated_at)}</Td>
                      <Td className="text-end">
                        <Link href={`/instructor/banks/${b.id}`} className="rounded-md border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50">{t("open")}</Link>
                      </Td>
                    </tr>
                  ))}
                </Table>
              </>
            );
          }}
        </Query>
      </Card>
      <Modal title={t("new")} open={open} onClose={() => setOpen(false)}>
        <div className="space-y-3">
          {courses.length ? (
            <Field label={t("course")} hint={t("courseHint")}>
              <Select value={courseId} onChange={(e) => setCourseId(e.target.value)}>
                {courses.map((c) => <option key={c.course_id} value={c.course_id}>{c.course_code} · {fmt.name(c.title_en, c.title_ar)}</option>)}
              </Select>
            </Field>
          ) : (
            <p className="text-sm text-slate-500">{t("noCourses")}</p>
          )}
          <Field label={t("bankTitle")}><Input value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} /></Field>
          <Field label={t("description")}><Textarea rows={3} maxLength={2000} value={description} onChange={(e) => setDescription(e.target.value)} /></Field>
          <ErrorBox error={create.error} />
          <Button busy={create.isPending} disabled={!courseId || !title.trim()} onClick={() => create.mutate()}>{t("create")}</Button>
        </div>
      </Modal>
    </div>
  );
}
