"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useParams } from "next/navigation";
import { useMemo, useState } from "react";
import {
  AnswerText, DIFFICULTIES, emptyQuestion, fromApi, problemOf, QUESTION_TYPES, QuestionEditor, toBody,
  type ApiQuestion, type Difficulty, type QuestionDraft,
} from "@/components/question-editor";
import { Badge, Button, Card, ErrorBox, Field, Modal, Notice, PageHeader, Query, Select, Table, Td, Textarea } from "@/components/ui";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";

type BankQuestion = ApiQuestion & { id: string; difficulty: Difficulty; tags: string[] | null; updated_at: string };
type BankDetail = {
  id: string; course_id: string; course_code: string; title: string; description: string | null; owner_user_id: string; updated_at: string;
  questions: BankQuestion[];
};

const IMPORT_EXAMPLE = JSON.stringify(
  [
    { type: "mcq", prompt: "2 + 2 = ?", options: ["3", "4", "5"], correct_answer: 1, points: 1, difficulty: "easy", tags: ["arithmetic"] },
    { type: "multi_select", prompt: "Prime numbers?", options: ["2", "4", "5"], correct_answer: [0, 2], points: 2 },
    { type: "true_false", prompt: "Zero is even.", correct_answer: true },
    { type: "short_answer", prompt: "Capital of Lebanon?", correct_answer: ["Beirut"] },
    { type: "numeric", prompt: "Pi to two decimals?", correct_answer: { value: 3.14, tolerance: 0.01 }, explanation: "3.14159…" },
  ],
  null,
  2,
);
const DIFFICULTY_TONE = { easy: "green", medium: "amber", hard: "red" } as const;

/** Parse pasted JSON into question bodies; returns a teach.bank.importErrors.* key on failure. */
function parseImport(raw: string): { questions?: Record<string, unknown>[]; error?: string; index?: number } {
  let data: unknown;
  try {
    data = JSON.parse(raw);
  } catch {
    return { error: "json" };
  }
  const list = Array.isArray(data) ? data : data && typeof data === "object" && Array.isArray((data as { questions?: unknown }).questions) ? (data as { questions: unknown[] }).questions : null;
  if (!list) return { error: "shape" };
  if (!list.length) return { error: "empty" };
  if (list.length > 200) return { error: "tooMany" };
  for (const [index, q] of list.entries()) {
    if (!q || typeof q !== "object") return { error: "item", index };
    const item = q as Record<string, unknown>;
    if (!QUESTION_TYPES.includes(item.type as (typeof QUESTION_TYPES)[number])) return { error: "type", index };
    if (typeof item.prompt !== "string" || !item.prompt.trim()) return { error: "prompt", index };
    if (!("correct_answer" in item)) return { error: "answer", index };
    if (item.difficulty !== undefined && !DIFFICULTIES.includes(item.difficulty as Difficulty)) return { error: "difficulty", index };
  }
  return { questions: list as Record<string, unknown>[] };
}

export default function BankPage() {
  const { id } = useParams<{ id: string }>();
  const t = useTranslations("teach.bank");
  const tq = useTranslations("teach.question");
  const fmt = useFmt();
  const client = useQueryClient();
  const bank = useQuery({ queryKey: ["question-bank", id], queryFn: () => api<BankDetail>(`/question-banks/${id}`) });
  const [difficulty, setDifficulty] = useState("");
  const [tag, setTag] = useState("");
  const [type, setType] = useState("");
  const [editing, setEditing] = useState<{ id?: string; draft: QuestionDraft } | null>(null);
  const [deleting, setDeleting] = useState<BankQuestion | null>(null);
  const [importOpen, setImportOpen] = useState(false);
  const [raw, setRaw] = useState("");
  const [importProblem, setImportProblem] = useState<{ error: string; index?: number } | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const refresh = () => {
    client.invalidateQueries({ queryKey: ["question-bank", id] });
    client.invalidateQueries({ queryKey: ["question-banks"] });
  };
  const save = useMutation({
    mutationFn: (e: { id?: string; draft: QuestionDraft }) =>
      e.id
        ? api(`/bank-questions/${e.id}`, { method: "PUT", body: toBody(e.draft, true) })
        : api(`/question-banks/${id}/questions`, { method: "POST", body: { questions: [toBody(e.draft, true)] } }),
    onSuccess: (_, e) => { setEditing(null); setNotice(e.id ? t("saved") : t("added")); refresh(); },
  });
  const remove = useMutation({
    mutationFn: (questionId: string) => api(`/bank-questions/${questionId}`, { method: "DELETE" }),
    onSuccess: () => { setDeleting(null); setNotice(t("deleted")); refresh(); },
  });
  const importMany = useMutation({
    mutationFn: (questions: Record<string, unknown>[]) => api<{ ids: string[] }>(`/question-banks/${id}/questions`, { method: "POST", body: { questions } }),
    onSuccess: (result) => { setImportOpen(false); setRaw(""); setNotice(t("imported", { n: result.ids.length })); refresh(); },
  });
  const allTags = useMemo(() => [...new Set((bank.data?.questions ?? []).flatMap((q) => q.tags ?? []))].sort(), [bank.data]);
  const runImport = () => {
    importMany.reset();
    const parsed = parseImport(raw);
    if (parsed.error) return setImportProblem({ error: parsed.error, index: parsed.index });
    setImportProblem(null);
    importMany.mutate(parsed.questions!);
  };
  return (
    <div>
      <Link href="/instructor/banks" className="text-sm text-brand-700">← {t("back")}</Link>
      <Query query={bank}>
        {(b) => {
          const rows = b.questions.filter(
            (q) => (!difficulty || q.difficulty === difficulty) && (!tag || (q.tags ?? []).includes(tag)) && (!type || q.type === type),
          );
          const counts = Object.fromEntries(DIFFICULTIES.map((d) => [d, b.questions.filter((q) => q.difficulty === d).length]));
          return (
            <>
              <PageHeader
                title={<span><span dir="ltr">{b.course_code}</span> · {b.title}</span>}
                subtitle={b.description ?? t("subtitle")}
                actions={
                  <div className="flex flex-wrap gap-2">
                    <Button variant="secondary" onClick={() => { setImportProblem(null); importMany.reset(); setImportOpen(true); }}>{t("import")}</Button>
                    <Button onClick={() => { save.reset(); setEditing({ draft: emptyQuestion() }); }}>{t("add")}</Button>
                  </div>
                }
              />
              {notice && <div className="mb-4"><Notice>{notice}</Notice></div>}
              <ErrorBox error={remove.error} />
              <Card>
                <div className="mb-3 flex flex-wrap items-end gap-3">
                  <Field label={tq("type")}>
                    <Select value={type} onChange={(e) => setType(e.target.value)} className="!w-48">
                      <option value="">{t("all")}</option>
                      {QUESTION_TYPES.map((x) => <option key={x} value={x}>{tq(`types.${x}`)}</option>)}
                    </Select>
                  </Field>
                  <Field label={tq("difficulty")}>
                    <Select value={difficulty} onChange={(e) => setDifficulty(e.target.value)} className="!w-40">
                      <option value="">{t("all")}</option>
                      {DIFFICULTIES.map((d) => <option key={d} value={d}>{tq(`levels.${d}`)} ({counts[d]})</option>)}
                    </Select>
                  </Field>
                  <Field label={t("tag")}>
                    <Select value={tag} onChange={(e) => setTag(e.target.value)} className="!w-40">
                      <option value="">{t("all")}</option>
                      {allTags.map((x) => <option key={x} value={x}>{x}</option>)}
                    </Select>
                  </Field>
                  <span className="pb-2 text-sm text-slate-500">{t("showing", { n: rows.length, total: b.questions.length })}</span>
                </div>
                <Table head={[tq("type"), tq("prompt"), t("answer"), tq("difficulty"), tq("tags"), tq("points"), ""]} empty={!rows.length}>
                  {rows.map((q) => (
                    <tr key={q.id}>
                      <Td><Badge>{tq(`types.${q.type}`)}</Badge></Td>
                      <Td><span className="line-clamp-3 whitespace-pre-line">{q.prompt}</span></Td>
                      <Td className="text-xs"><AnswerText type={q.type} options={q.options} answer={q.correct_answer} /></Td>
                      <Td><Badge tone={DIFFICULTY_TONE[q.difficulty] ?? "gray"}>{tq(`levels.${q.difficulty}`)}</Badge></Td>
                      <Td>
                        <div className="flex flex-wrap gap-1">
                          {(q.tags ?? []).map((x) => (
                            <button key={x} type="button" onClick={() => setTag(x)} className="rounded-full bg-slate-100 px-2 py-0.5 text-xs text-slate-700 hover:bg-slate-200">{x}</button>
                          ))}
                        </div>
                      </Td>
                      <Td>{fmt.number(q.points)}</Td>
                      <Td className="whitespace-nowrap text-end">
                        <Button variant="secondary" onClick={() => { save.reset(); setEditing({ id: q.id, draft: fromApi(q) }); }}>{t("edit")}</Button>{" "}
                        <Button variant="ghost" onClick={() => setDeleting(q)}>{t("delete")}</Button>
                      </Td>
                    </tr>
                  ))}
                </Table>
              </Card>
            </>
          );
        }}
      </Query>

      <Modal title={editing?.id ? t("editTitle") : t("add")} open={!!editing} onClose={() => setEditing(null)}>
        {editing && (
          <div className="space-y-3">
            <QuestionEditor bankFields value={editing.draft} onChange={(draft) => setEditing({ ...editing, draft })} />
            <ErrorBox error={save.error} />
            <Button busy={save.isPending} disabled={!!problemOf(editing.draft)} onClick={() => save.mutate(editing)}>{t("save")}</Button>
          </div>
        )}
      </Modal>

      <Modal title={t("confirmDelete")} open={!!deleting} onClose={() => setDeleting(null)}>
        {deleting && (
          <div className="space-y-3">
            <p className="text-sm">{t("deleteText")}</p>
            <p className="rounded-md bg-slate-50 p-2 text-sm">{deleting.prompt}</p>
            <div className="flex gap-2">
              <Button variant="danger" busy={remove.isPending} onClick={() => remove.mutate(deleting.id)}>{t("delete")}</Button>
              <Button variant="secondary" onClick={() => setDeleting(null)}>{t("cancel")}</Button>
            </div>
          </div>
        )}
      </Modal>

      <Modal title={t("import")} open={importOpen} onClose={() => setImportOpen(false)}>
        <div className="space-y-3">
          <p className="text-sm text-slate-600">{t("importHelp")}</p>
          <Field label={t("importJson")}>
            <Textarea rows={12} dir="ltr" spellCheck={false} className="font-mono text-xs" value={raw} onChange={(e) => setRaw(e.target.value)} placeholder={IMPORT_EXAMPLE} />
          </Field>
          <details className="text-xs">
            <summary className="cursor-pointer text-brand-700">{t("example")}</summary>
            <pre dir="ltr" className="mt-2 overflow-x-auto rounded-md bg-slate-50 p-2">{IMPORT_EXAMPLE}</pre>
            <Button variant="ghost" className="mt-1 !px-0 text-xs" onClick={() => setRaw(IMPORT_EXAMPLE)}>{t("useExample")}</Button>
          </details>
          {importProblem && (
            <div role="alert" className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">
              {importProblem.index !== undefined && <span className="font-medium">{t("atQuestion", { n: importProblem.index + 1 })} </span>}
              {t(`importErrors.${importProblem.error}`)}
            </div>
          )}
          <ErrorBox error={importMany.error} />
          {importMany.error ? <p className="text-xs text-slate-500">{t("importApiHint")}</p> : null}
          <Button busy={importMany.isPending} disabled={!raw.trim()} onClick={runImport}>{t("importRun")}</Button>
        </div>
      </Modal>
    </div>
  );
}
