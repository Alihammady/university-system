"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { StatusBadge } from "@/components/academic";
import { Badge, Button, Card, ErrorBox, Field, Input, Modal, Notice, PageHeader, Query, Select, Table, Tabs, Td, Textarea } from "@/components/ui";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";
import type { Items, Section } from "@/lib/types";

type Tab = "roster" | "attendance" | "gradebook" | "assessments" | "communication";
type RosterRow = { enrollment_id: string; status: string; full_name_en: string; full_name_ar: string | null; email: string; student_number: string | null; absence_pct: string | null };

export default function SectionWorkspace() {
  const { id } = useParams<{ id: string }>();
  const t = useTranslations("instructor.section");
  const fmt = useFmt();
  const [tab, setTab] = useState<Tab>("roster");
  const section = useQuery({ queryKey: ["section", id], queryFn: () => api<Section>(`/sections/${id}`) });
  const roster = useQuery({ queryKey: ["roster", id], queryFn: () => api<Items<RosterRow>>(`/sections/${id}/roster`) });
  return (
    <div>
      <Link href="/instructor" className="text-sm text-brand-700">← {t("back")}</Link>
      <Query query={section}>
        {(s) => (
          <PageHeader
            title={<span><span dir="ltr">{s.course_code}-{s.section_code}</span> · {fmt.name(s.title_en, s.title_ar)}</span>}
            subtitle={`${s.semester_code} · ${t("enrolled", { n: s.enrolled_count, capacity: s.capacity })}`}
          />
        )}
      </Query>
      <Tabs<Tab>
        active={tab}
        onChange={setTab}
        tabs={(["roster", "attendance", "gradebook", "assessments", "communication"] as Tab[]).map((key) => ({ key, label: t(`tabs.${key}`) }))}
      />
      {tab === "roster" && (
        <Card>
          <Query query={roster}>
            {(data) => (
              <Table head={[t("student"), t("number"), t("email"), t("status"), t("absence")]} empty={!data.items.length}>
                {data.items.map((r) => (
                  <tr key={r.enrollment_id}>
                    <Td>{fmt.name(r.full_name_en, r.full_name_ar)}</Td>
                    <Td><span dir="ltr">{r.student_number}</span></Td>
                    <Td><span dir="ltr">{r.email}</span></Td>
                    <Td><StatusBadge status={r.status} /></Td>
                    <Td>{r.absence_pct === null ? "—" : fmt.pct(r.absence_pct)}</Td>
                  </tr>
                ))}
              </Table>
            )}
          </Query>
        </Card>
      )}
      {tab === "attendance" && <AttendanceTab sectionId={id} roster={roster.data?.items ?? []} />}
      {tab === "gradebook" && <GradebookTab sectionId={id} />}
      {tab === "assessments" && <AssessmentsTab sectionId={id} />}
      {tab === "communication" && <CommunicationTab sectionId={id} />}
    </div>
  );
}

type AttendanceSession = { id: string; meeting_date: string; recorded: number; present: number; absent: number; statuses: Record<string, string> | null };

function AttendanceTab({ sectionId, roster }: { sectionId: string; roster: RosterRow[] }) {
  const t = useTranslations("instructor.attendance");
  const ts = useTranslations("status");
  const fmt = useFmt();
  const client = useQueryClient();
  const today = new Date().toISOString().slice(0, 10);
  const [date, setDate] = useState(today);
  const sessions = useQuery({ queryKey: ["attendance-sessions", sectionId], queryFn: () => api<Items<AttendanceSession>>(`/sections/${sectionId}/attendance`) });
  const active = roster.filter((r) => r.status === "enrolled");
  const existing = sessions.data?.items.find((s) => s.meeting_date === date);
  const [marks, setMarks] = useState<Record<string, string>>({});
  useEffect(() => {
    setMarks(Object.fromEntries(active.map((r) => [r.enrollment_id, existing?.statuses?.[r.enrollment_id] ?? "present"])));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [date, sessions.data, roster.length]);
  const save = useMutation({
    mutationFn: () => api(`/sections/${sectionId}/attendance`, { method: "POST", body: { meeting_date: date, records: Object.entries(marks).map(([enrollment_id, status]) => ({ enrollment_id, status })) } }),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["attendance-sessions", sectionId] });
      client.invalidateQueries({ queryKey: ["roster", sectionId] });
    },
  });
  return (
    <div className="grid gap-6 lg:grid-cols-3">
      <Card title={t("take")} className="lg:col-span-2">
        <div className="mb-3 flex flex-wrap items-end gap-3">
          <Field label={t("date")}><Input type="date" value={date} max={today} onChange={(e) => setDate(e.target.value)} /></Field>
          <Button variant="secondary" onClick={() => setMarks(Object.fromEntries(active.map((r) => [r.enrollment_id, "present"])))}>{t("allPresent")}</Button>
        </div>
        <Table head={[t("student"), t("status")]} empty={!active.length}>
          {active.map((r) => (
            <tr key={r.enrollment_id}>
              <Td>{fmt.name(r.full_name_en, r.full_name_ar)}</Td>
              <Td>
                <Select value={marks[r.enrollment_id] ?? "present"} onChange={(e) => setMarks({ ...marks, [r.enrollment_id]: e.target.value })} className="!w-40">
                  {["present", "late", "absent", "excused"].map((s) => <option key={s} value={s}>{ts(s)}</option>)}
                </Select>
              </Td>
            </tr>
          ))}
        </Table>
        <div className="mt-3 flex items-center gap-3">
          <Button busy={save.isPending} disabled={!active.length} onClick={() => save.mutate()}>{existing ? t("update") : t("save")}</Button>
          {save.isSuccess && <Notice>{t("saved")}</Notice>}
        </div>
        <div className="mt-2"><ErrorBox error={save.error} /></div>
      </Card>
      <Card title={t("history")}>
        <Query query={sessions}>
          {(data) => (
            <ul className="divide-y divide-slate-100 text-sm">
              {data.items.map((s) => (
                <li key={s.id} className="flex justify-between py-2">
                  <button className="text-brand-700" onClick={() => setDate(s.meeting_date)}>{fmt.date(s.meeting_date)}</button>
                  <span className="text-slate-600">{t("summary", { present: s.present, absent: s.absent })}</span>
                </li>
              ))}
            </ul>
          )}
        </Query>
      </Card>
    </div>
  );
}

type Gradebook = {
  items: { id: string; name: string; weight: string }[];
  students: { enrollment_id: string; full_name_en: string; full_name_ar: string | null; student_number: string | null; final_grade_id: string | null; final_status: string | null; letter: string | null; numeric_score: string | null; scores: Record<string, { score: string; status: string }> }[];
  locked: boolean;
};

function GradebookTab({ sectionId }: { sectionId: string }) {
  const t = useTranslations("instructor.gradebook");
  const fmt = useFmt();
  const client = useQueryClient();
  const book = useQuery({ queryKey: ["gradebook", sectionId], queryFn: () => api<Gradebook>(`/sections/${sectionId}/gradebook`) });
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [itemName, setItemName] = useState("");
  const [itemWeight, setItemWeight] = useState("");
  const [amend, setAmend] = useState<Gradebook["students"][number] | null>(null);
  const [amendScore, setAmendScore] = useState("");
  const [amendReason, setAmendReason] = useState("");
  const [confirmSubmit, setConfirmSubmit] = useState(false);
  const refresh = () => client.invalidateQueries({ queryKey: ["gradebook", sectionId] });
  const save = useMutation({
    mutationFn: (release: boolean) =>
      api(`/sections/${sectionId}/scores`, {
        method: "PUT",
        body: {
          release,
          scores: Object.entries(edits).filter(([, v]) => v !== "").map(([key, score]) => {
            const [enrollment_id, grade_item_id] = key.split("|");
            return { enrollment_id, grade_item_id, score: Number(score) };
          }),
        },
      }),
    onSuccess: () => { setEdits({}); refresh(); },
  });
  const addItem = useMutation({
    mutationFn: () => api(`/sections/${sectionId}/grade-items`, { method: "POST", body: { name: itemName, weight: Number(itemWeight) } }),
    onSuccess: () => { setItemName(""); setItemWeight(""); refresh(); },
  });
  const submitFinal = useMutation({
    mutationFn: () => api<{ submitted: number }>(`/sections/${sectionId}/final-grades/submit`, { method: "POST" }),
    onSuccess: () => { setConfirmSubmit(false); refresh(); },
  });
  const requestAmend = useMutation({
    mutationFn: () => api(`/final-grades/${amend?.final_grade_id}/change-requests`, { method: "POST", body: { proposed_score: Number(amendScore), reason: amendReason } }),
    onSuccess: () => { setAmend(null); setAmendScore(""); setAmendReason(""); },
  });
  const total = useMemo(() => (book.data?.items ?? []).reduce((sum, item) => sum + Number(item.weight), 0), [book.data]);
  return (
    <Query query={book}>
      {(data) => (
        <div className="space-y-4">
          {data.locked && <Notice tone="blue">{t("locked")}</Notice>}
          {requestAmend.isSuccess && <Notice>{t("amendSent")}</Notice>}
          <ErrorBox error={save.error || addItem.error || submitFinal.error} />
          <Card
            title={t("title")}
            actions={
              !data.locked && (
                <div className="flex flex-wrap gap-2">
                  <Button variant="secondary" busy={save.isPending && save.variables === false} disabled={!Object.keys(edits).length} onClick={() => save.mutate(false)}>{t("saveDraft")}</Button>
                  <Button variant="secondary" busy={save.isPending && save.variables === true} disabled={!Object.keys(edits).length} onClick={() => save.mutate(true)}>{t("saveRelease")}</Button>
                  <Button onClick={() => setConfirmSubmit(true)}>{t("submitFinal")}</Button>
                </div>
              )
            }
          >
            <p className="mb-3 text-xs text-slate-500">{t("hint", { total: fmt.number(total) })}</p>
            <Table head={[t("student"), ...data.items.map((i) => `${i.name} (${fmt.number(i.weight)})`), t("final")]} empty={!data.students.length}>
              {data.students.map((s) => (
                <tr key={s.enrollment_id}>
                  <Td>{fmt.name(s.full_name_en, s.full_name_ar)}<div className="text-xs text-slate-500" dir="ltr">{s.student_number}</div></Td>
                  {data.items.map((item) => {
                    const key = `${s.enrollment_id}|${item.id}`;
                    const current = s.scores[item.id];
                    return (
                      <Td key={item.id}>
                        {data.locked ? (
                          fmt.number(current?.score)
                        ) : (
                          <Input
                            type="number" min={0} max={Number(item.weight)} step="0.5" className="!w-24"
                            aria-label={`${s.full_name_en} ${item.name}`}
                            value={edits[key] ?? current?.score ?? ""}
                            onChange={(e) => setEdits({ ...edits, [key]: e.target.value })}
                          />
                        )}
                        {current?.status === "released" && <div className="text-xs text-emerald-700">{t("released")}</div>}
                      </Td>
                    );
                  })}
                  <Td>
                    {s.letter ? <strong>{s.letter}</strong> : "—"} {s.numeric_score && <span className="text-xs text-slate-500">({fmt.number(s.numeric_score)})</span>}
                    <div><StatusBadge status={s.final_status} /></div>
                    {s.final_status === "published" && (
                      <Button variant="ghost" className="!px-0 text-xs" onClick={() => { setAmend(s); setAmendScore(s.numeric_score ?? ""); }}>{t("requestChange")}</Button>
                    )}
                  </Td>
                </tr>
              ))}
            </Table>
          </Card>
          {!data.locked && (
            <Card title={t("addItem")}>
              <div className="flex flex-wrap items-end gap-3">
                <Field label={t("itemName")}><Input value={itemName} onChange={(e) => setItemName(e.target.value)} /></Field>
                <Field label={t("weight")}><Input type="number" min={1} max={100} value={itemWeight} onChange={(e) => setItemWeight(e.target.value)} className="!w-28" /></Field>
                <Button busy={addItem.isPending} disabled={!itemName || !itemWeight} onClick={() => addItem.mutate()}>{t("add")}</Button>
              </div>
            </Card>
          )}
          <Modal title={t("submitFinal")} open={confirmSubmit} onClose={() => setConfirmSubmit(false)}>
            <p className="mb-4 text-sm">{t("confirmSubmit")}</p>
            <ErrorBox error={submitFinal.error} />
            <div className="mt-3 flex gap-2">
              <Button busy={submitFinal.isPending} onClick={() => submitFinal.mutate()}>{t("confirm")}</Button>
              <Button variant="secondary" onClick={() => setConfirmSubmit(false)}>{t("cancel")}</Button>
            </div>
          </Modal>
          <Modal title={t("requestChange")} open={!!amend} onClose={() => setAmend(null)}>
            <p className="mb-3 text-sm text-slate-600">{t("amendHelp")}</p>
            <div className="space-y-3">
              <Field label={t("proposedScore")}><Input type="number" min={0} max={100} value={amendScore} onChange={(e) => setAmendScore(e.target.value)} /></Field>
              <Field label={t("reason")}><Textarea rows={3} value={amendReason} onChange={(e) => setAmendReason(e.target.value)} /></Field>
              <ErrorBox error={requestAmend.error} />
              <Button busy={requestAmend.isPending} disabled={amendReason.trim().length < 5 || amendScore === ""} onClick={() => requestAmend.mutate()}>{t("sendRequest")}</Button>
            </div>
          </Modal>
        </div>
      )}
    </Query>
  );
}

type AssessmentRow = { id: string; type: string; title: string; status: string; due_at: string | null; max_points: string; submissions: number };
type QuestionDraft = { type: "mcq" | "true_false"; prompt: string; options: string[]; correct_answer: number | boolean; points: number };
type SubmissionRow = { id: string; full_name_en: string; full_name_ar: string | null; student_number: string | null; submitted_at: string | null; late: boolean; auto_score: string | null; answers: { text?: string } | null; status: string };

function AssessmentsTab({ sectionId }: { sectionId: string }) {
  const t = useTranslations("instructor.assessments");
  const ts = useTranslations("status");
  const fmt = useFmt();
  const client = useQueryClient();
  const list = useQuery({ queryKey: ["section-assessments", sectionId], queryFn: () => api<Items<AssessmentRow>>(`/sections/${sectionId}/assessments`) });
  const [open, setOpen] = useState(false);
  const [viewing, setViewing] = useState<AssessmentRow | null>(null);
  const [type, setType] = useState<"assignment" | "quiz">("assignment");
  const [title, setTitle] = useState("");
  const [instructions, setInstructions] = useState("");
  const [due, setDue] = useState("");
  const [points, setPoints] = useState("10");
  const [limit, setLimit] = useState("");
  const [questions, setQuestions] = useState<QuestionDraft[]>([]);
  const submissions = useQuery({
    queryKey: ["submissions", viewing?.id],
    queryFn: () => api<Items<SubmissionRow>>(`/assessments/${viewing?.id}/submissions`),
    enabled: !!viewing,
  });
  const create = useMutation({
    mutationFn: () =>
      api(`/sections/${sectionId}/assessments`, {
        method: "POST",
        body: {
          type, title, instructions: instructions || null, due_at: new Date(due).toISOString(), max_points: Number(points) || 1,
          time_limit_minutes: limit ? Number(limit) : null,
          questions: type === "quiz" ? questions.map((q) => ({ ...q, options: q.type === "mcq" ? q.options : null })) : [],
        },
      }),
    onSuccess: () => {
      setOpen(false); setTitle(""); setInstructions(""); setDue(""); setQuestions([]);
      client.invalidateQueries({ queryKey: ["section-assessments", sectionId] });
    },
  });
  const updateQuestion = (index: number, patch: Partial<QuestionDraft>) => setQuestions(questions.map((q, i) => (i === index ? { ...q, ...patch } : q)));
  return (
    <>
      <Card title={t("title")} actions={<Button onClick={() => setOpen(true)}>{t("new")}</Button>}>
        <Query query={list}>
          {(data) => (
            <Table head={[t("titleCol"), t("type"), t("due"), t("status"), t("submissions"), ""]} empty={!data.items.length}>
              {data.items.map((a) => (
                <tr key={a.id}>
                  <Td>{a.title}</Td>
                  <Td>{ts(a.type)}</Td>
                  <Td>{fmt.dateTime(a.due_at)}</Td>
                  <Td><StatusBadge status={a.status} /></Td>
                  <Td>{a.submissions}</Td>
                  <Td className="text-end"><Button variant="secondary" onClick={() => setViewing(a)}>{t("view")}</Button></Td>
                </tr>
              ))}
            </Table>
          )}
        </Query>
      </Card>
      <Modal title={viewing?.title ?? ""} open={!!viewing} onClose={() => setViewing(null)}>
        <Query query={submissions}>
          {(data) => (
            <Table head={[t("student"), t("submittedAt"), t("score"), t("answer")]} empty={!data.items.length}>
              {data.items.map((s) => (
                <tr key={s.id}>
                  <Td>{fmt.name(s.full_name_en, s.full_name_ar)}</Td>
                  <Td>{fmt.dateTime(s.submitted_at)} {s.late && <Badge tone="amber">{t("late")}</Badge>}</Td>
                  <Td>{fmt.number(s.auto_score)}</Td>
                  <Td><span className="line-clamp-3 text-xs">{s.answers?.text ?? "—"}</span></Td>
                </tr>
              ))}
            </Table>
          )}
        </Query>
      </Modal>
      <Modal title={t("new")} open={open} onClose={() => setOpen(false)}>
        <div className="space-y-3">
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label={t("type")}>
              <Select value={type} onChange={(e) => setType(e.target.value as "assignment" | "quiz")}>
                <option value="assignment">{ts("assignment")}</option>
                <option value="quiz">{ts("quiz")}</option>
              </Select>
            </Field>
            <Field label={t("titleCol")}><Input value={title} onChange={(e) => setTitle(e.target.value)} /></Field>
            <Field label={t("due")}><Input type="datetime-local" value={due} onChange={(e) => setDue(e.target.value)} /></Field>
            {type === "assignment" ? (
              <Field label={t("maxPoints")}><Input type="number" min={1} value={points} onChange={(e) => setPoints(e.target.value)} /></Field>
            ) : (
              <Field label={t("timeLimit")}><Input type="number" min={1} value={limit} onChange={(e) => setLimit(e.target.value)} /></Field>
            )}
          </div>
          <Field label={t("instructions")}><Textarea rows={3} value={instructions} onChange={(e) => setInstructions(e.target.value)} /></Field>
          {type === "quiz" && (
            <div className="space-y-3">
              {questions.map((q, index) => (
                <div key={index} className="rounded-md border border-slate-200 p-3">
                  <div className="mb-2 flex gap-2">
                    <Select value={q.type} className="!w-44" onChange={(e) => updateQuestion(index, { type: e.target.value as QuestionDraft["type"], correct_answer: e.target.value === "mcq" ? 0 : true })}>
                      <option value="mcq">{t("mcq")}</option>
                      <option value="true_false">{t("trueFalse")}</option>
                    </Select>
                    <Input placeholder={t("prompt")} value={q.prompt} onChange={(e) => updateQuestion(index, { prompt: e.target.value })} />
                    <Button variant="ghost" onClick={() => setQuestions(questions.filter((_, i) => i !== index))}>{t("remove")}</Button>
                  </div>
                  {q.type === "mcq" ? (
                    q.options.map((option, i) => (
                      <label key={i} className="mb-1 flex items-center gap-2 text-sm">
                        <input type="radio" checked={q.correct_answer === i} onChange={() => updateQuestion(index, { correct_answer: i })} aria-label={t("correct")} />
                        <Input value={option} placeholder={t("option", { n: i + 1 })} onChange={(e) => updateQuestion(index, { options: q.options.map((o, j) => (j === i ? e.target.value : o)) })} />
                      </label>
                    ))
                  ) : (
                    <Select value={String(q.correct_answer)} className="!w-40" onChange={(e) => updateQuestion(index, { correct_answer: e.target.value === "true" })}>
                      <option value="true">{t("true")}</option>
                      <option value="false">{t("false")}</option>
                    </Select>
                  )}
                </div>
              ))}
              <Button variant="secondary" onClick={() => setQuestions([...questions, { type: "mcq", prompt: "", options: ["", "", ""], correct_answer: 0, points: 1 }])}>{t("addQuestion")}</Button>
              <p className="text-xs text-slate-500">{t("quizHint")}</p>
            </div>
          )}
          <ErrorBox error={create.error} />
          <Button busy={create.isPending} disabled={!title || !due || (type === "quiz" && !questions.length)} onClick={() => create.mutate()}>{t("publish")}</Button>
        </div>
      </Modal>
    </>
  );
}

function CommunicationTab({ sectionId }: { sectionId: string }) {
  const t = useTranslations("instructor.communication");
  const [titleEn, setTitleEn] = useState("");
  const [titleAr, setTitleAr] = useState("");
  const [bodyEn, setBodyEn] = useState("");
  const [bodyAr, setBodyAr] = useState("");
  const [mTitle, setMTitle] = useState("");
  const [mKind, setMKind] = useState<"link" | "text">("link");
  const [mValue, setMValue] = useState("");
  const client = useQueryClient();
  const materials = useQuery({ queryKey: ["materials", sectionId], queryFn: () => api<Items<{ id: string; title: string; kind: string; url: string | null; body: string | null }>>(`/sections/${sectionId}/materials`) });
  const announce = useMutation({
    mutationFn: () => api(`/sections/${sectionId}/announcements`, { method: "POST", body: { title_en: titleEn || null, title_ar: titleAr || null, body_en: bodyEn || null, body_ar: bodyAr || null } }),
    onSuccess: () => { setTitleEn(""); setTitleAr(""); setBodyEn(""); setBodyAr(""); },
  });
  const addMaterial = useMutation({
    mutationFn: () => api(`/sections/${sectionId}/materials`, { method: "POST", body: { title: mTitle, kind: mKind, url: mKind === "link" ? mValue : null, body: mKind === "text" ? mValue : null } }),
    onSuccess: () => { setMTitle(""); setMValue(""); client.invalidateQueries({ queryKey: ["materials", sectionId] }); },
  });
  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <Card title={t("announcement")}>
        <div className="space-y-3">
          <Field label={t("titleEn")}><Input value={titleEn} onChange={(e) => setTitleEn(e.target.value)} dir="ltr" /></Field>
          <Field label={t("bodyEn")}><Textarea rows={3} value={bodyEn} onChange={(e) => setBodyEn(e.target.value)} dir="ltr" /></Field>
          <Field label={t("titleAr")}><Input value={titleAr} onChange={(e) => setTitleAr(e.target.value)} dir="rtl" /></Field>
          <Field label={t("bodyAr")}><Textarea rows={3} value={bodyAr} onChange={(e) => setBodyAr(e.target.value)} dir="rtl" /></Field>
          <ErrorBox error={announce.error} />
          {announce.isSuccess && <Notice>{t("published")}</Notice>}
          <Button busy={announce.isPending} disabled={!(titleEn || titleAr) || !(bodyEn || bodyAr)} onClick={() => announce.mutate()}>{t("publish")}</Button>
        </div>
      </Card>
      <Card title={t("materials")}>
        <Query query={materials}>
          {(data) => (
            <ul className="mb-4 divide-y divide-slate-100 text-sm">
              {data.items.map((m) => (
                <li key={m.id} className="py-2">
                  {m.url ? <a href={m.url} target="_blank" rel="noopener noreferrer" className="text-brand-700 underline">{m.title}</a> : <span className="font-medium">{m.title}</span>}
                  {m.body && <p className="text-xs text-slate-600">{m.body}</p>}
                </li>
              ))}
              {!data.items.length && <li className="py-2 text-slate-500">{t("noMaterials")}</li>}
            </ul>
          )}
        </Query>
        <div className="space-y-3">
          <Field label={t("materialTitle")}><Input value={mTitle} onChange={(e) => setMTitle(e.target.value)} /></Field>
          <Field label={t("kind")}>
            <Select value={mKind} onChange={(e) => setMKind(e.target.value as "link" | "text")}>
              <option value="link">{t("link")}</option>
              <option value="text">{t("text")}</option>
            </Select>
          </Field>
          <Field label={mKind === "link" ? t("url") : t("content")} hint={t("filesNote")}>
            {mKind === "link" ? <Input value={mValue} onChange={(e) => setMValue(e.target.value)} dir="ltr" /> : <Textarea rows={3} value={mValue} onChange={(e) => setMValue(e.target.value)} />}
          </Field>
          <ErrorBox error={addMaterial.error} />
          <Button busy={addMaterial.isPending} disabled={!mTitle || !mValue} onClick={() => addMaterial.mutate()}>{t("addMaterial")}</Button>
        </div>
      </Card>
    </div>
  );
}
