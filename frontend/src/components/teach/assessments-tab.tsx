"use client";

// Instructor assessments: assignment and quiz builder (all question types, attempts, timing,
// shuffling, result release, question-bank draws), submissions and grading with feedback.

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { StatusBadge } from "@/components/academic";
import { SubmissionFiles, type AttachedFile } from "@/components/files";
import { AnswerText, emptyQuestion, problemOf, QuestionEditor, toBody, type ApiQuestion, type QuestionDraft } from "@/components/question-editor";
import { Badge, Button, Card, ErrorBox, Field, Input, Modal, Notice, Query, Select, Table, Td, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";
import type { Items } from "@/lib/types";
import { fromLocalInput, num } from "./util";

type AssessmentRow = { id: string; type: string; title: string; status: string; opens_at: string | null; due_at: string | null; max_points: string; submissions: number };
type AssessmentDetail = {
  id: string; type: string; title: string; instructions: string | null; status: string; opens_at: string | null; due_at: string | null;
  max_points: string; time_limit_minutes: number | null; max_attempts: number; shuffle: boolean; results_release: string; draw_count: number | null;
  questions: (ApiQuestion & { id: string; position: number; bank_question_id: string | null })[];
};
type SubmissionRow = {
  id: string; attempt: number; status: string; submitted_at: string | null; late: boolean; auto_score: string | null; manual_score: string | null;
  feedback: string | null; graded_at: string | null; answers: { text?: string } | null; full_name_en: string; full_name_ar: string | null; student_number: string | null;
  files: AttachedFile[];
};
type SubmissionDetail = {
  id: string; attempt: number; status: string; submitted_at: string | null; auto_score: string | null; manual_score: string | null; feedback: string | null;
  answers: Record<string, unknown> | null; max_points: string; assessment_title: string; assessment_type: string; full_name_en: string; full_name_ar: string | null;
  questions?: (ApiQuestion & { id: string; given: unknown; earned: string | number })[];
  files: AttachedFile[];
};
type Bank = { id: string; title: string; course_code: string; question_count: number };
type Release = "immediate" | "after_close" | "manual";

export function AssessmentsTab({ sectionId, courseId }: { sectionId: string; courseId?: string }) {
  const t = useTranslations("instructor.assessments");
  const ta = useTranslations("teach.assess");
  const ts = useTranslations("status");
  const fmt = useFmt();
  const list = useQuery({ queryKey: ["section-assessments", sectionId], queryFn: () => api<Items<AssessmentRow>>(`/sections/${sectionId}/assessments`) });
  const [open, setOpen] = useState(false);
  const [viewing, setViewing] = useState<AssessmentRow | null>(null);
  const [created, setCreated] = useState(false);
  const client = useQueryClient();
  const publish = useMutation({
    mutationFn: (id: string) => api(`/assessments/${id}`, { method: "PATCH", body: { status: "published" } }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["section-assessments", sectionId] }),
  });
  return (
    <div className="space-y-4">
      {created && <Notice>{ta("created")}</Notice>}
      <ErrorBox error={publish.error} />
      <Card title={t("title")} actions={<Button onClick={() => { setCreated(false); setOpen(true); }}>{t("new")}</Button>}>
        <Query query={list}>
          {(data) => (
            <Table head={[t("titleCol"), t("type"), ta("opens"), t("due"), ta("points"), t("status"), t("submissions"), ""]} empty={!data.items.length}>
              {data.items.map((a) => (
                <tr key={a.id} className={viewing?.id === a.id ? "bg-brand-50" : undefined}>
                  <Td>{a.title}</Td>
                  <Td>{ts(a.type)}</Td>
                  <Td>{fmt.dateTime(a.opens_at)}</Td>
                  <Td>{fmt.dateTime(a.due_at)}</Td>
                  <Td>{fmt.number(a.max_points)}</Td>
                  <Td><StatusBadge status={a.status} /></Td>
                  <Td>{a.submissions}</Td>
                  <Td className="text-end">
                    <div className="flex justify-end gap-2">
                      {a.status === "draft" && (
                        <Button busy={publish.isPending && publish.variables === a.id} onClick={() => publish.mutate(a.id)}>{ta("publish")}</Button>
                      )}
                      <Button variant="secondary" onClick={() => setViewing(viewing?.id === a.id ? null : a)}>{t("view")}</Button>
                    </div>
                  </Td>
                </tr>
              ))}
            </Table>
          )}
        </Query>
      </Card>
      {viewing && <AssessmentPanel key={viewing.id} assessment={viewing} onClose={() => setViewing(null)} />}
      <Modal title={t("new")} open={open} onClose={() => setOpen(false)}>
        {open && <AssessmentBuilder sectionId={sectionId} courseId={courseId} onDone={() => { setOpen(false); setCreated(true); }} />}
      </Modal>
    </div>
  );
}

function AssessmentBuilder({ sectionId, courseId, onDone }: { sectionId: string; courseId?: string; onDone: () => void }) {
  const t = useTranslations("instructor.assessments");
  const ta = useTranslations("teach.assess");
  const tq = useTranslations("teach.question");
  const ts = useTranslations("status");
  const client = useQueryClient();
  const [type, setType] = useState<"assignment" | "quiz">("assignment");
  const [title, setTitle] = useState("");
  const [instructions, setInstructions] = useState("");
  const [opens, setOpens] = useState("");
  const [due, setDue] = useState("");
  const [points, setPoints] = useState("10");
  const [limit, setLimit] = useState("");
  const [attempts, setAttempts] = useState("1");
  const [shuffle, setShuffle] = useState(false);
  const [release, setRelease] = useState<Release>("after_close");
  const [publish, setPublish] = useState(true);
  const [source, setSource] = useState<"questions" | "bank">("questions");
  const [questions, setQuestions] = useState<QuestionDraft[]>([]);
  const [bankId, setBankId] = useState("");
  const [count, setCount] = useState("");
  const [difficulty, setDifficulty] = useState("");
  const [tags, setTags] = useState("");
  const banks = useQuery({
    queryKey: ["question-banks", courseId],
    queryFn: () => api<Items<Bank>>("/question-banks", { query: { course_id: courseId } }),
    enabled: type === "quiz" && source === "bank" && !!courseId,
  });
  const quizTotal = questions.reduce((sum, q) => sum + (Number(q.points) || 0), 0);
  const create = useMutation({
    mutationFn: () => {
      const quiz = type === "quiz";
      const fromBank = quiz && source === "bank";
      return api(`/sections/${sectionId}/assessments`, {
        method: "POST",
        body: {
          type,
          title: title.trim(),
          instructions: instructions.trim() || null,
          opens_at: fromLocalInput(opens),
          due_at: fromLocalInput(due),
          // The server computes a quiz's maximum from its questions.
          max_points: quiz ? Math.max(quizTotal, 1) : Number(points) || 1,
          time_limit_minutes: quiz && limit ? Number(limit) : null,
          max_attempts: quiz ? Number(attempts) || 1 : 1,
          shuffle: quiz ? shuffle : false,
          results_release: release,
          publish,
          questions: quiz && !fromBank ? questions.map((q) => toBody(q)) : [],
          from_bank: fromBank
            ? { bank_id: bankId, count: count ? Number(count) : null, difficulty: difficulty || null, tags: tags.split(",").map((x) => x.trim().toLowerCase()).filter(Boolean) }
            : null,
        },
      });
    },
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["section-assessments", sectionId] });
      client.invalidateQueries({ queryKey: ["gradebook", sectionId] });
      onDone();
    },
  });
  const datesOk = !!due && (!opens || new Date(opens) < new Date(due));
  const quizOk =
    type !== "quiz" ||
    (source === "bank" ? !!bankId : questions.length > 0 && questions.every((q) => !problemOf(q)));
  const updateQuestion = (index: number, next: QuestionDraft) => setQuestions(questions.map((q, i) => (i === index ? next : q)));
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label={t("type")}>
          <Select value={type} onChange={(e) => setType(e.target.value as "assignment" | "quiz")}>
            <option value="assignment">{ts("assignment")}</option>
            <option value="quiz">{ts("quiz")}</option>
          </Select>
        </Field>
        <Field label={t("titleCol")}><Input value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} /></Field>
        <Field label={ta("opensAt")} hint={ta("opensHint")}><Input type="datetime-local" value={opens} onChange={(e) => setOpens(e.target.value)} /></Field>
        <Field label={t("due")}><Input type="datetime-local" value={due} onChange={(e) => setDue(e.target.value)} /></Field>
        {type === "assignment" && (
          <Field label={t("maxPoints")}><Input type="number" min={1} max={1000} value={points} onChange={(e) => setPoints(e.target.value)} /></Field>
        )}
        <Field label={ta("release")}>
          <Select value={release} onChange={(e) => setRelease(e.target.value as Release)}>
            {(["immediate", "after_close", "manual"] as Release[]).map((r) => <option key={r} value={r}>{ta(`releases.${r}`)}</option>)}
          </Select>
        </Field>
      </div>
      <Field label={t("instructions")}><Textarea rows={3} maxLength={10000} value={instructions} onChange={(e) => setInstructions(e.target.value)} /></Field>

      {type === "quiz" && (
        <div className="space-y-4 rounded-md border border-slate-200 bg-slate-50 p-3">
          <h3 className="text-sm font-semibold">{ta("quizSettings")}</h3>
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label={t("timeLimit")} hint={ta("noLimitHint")}><Input type="number" min={1} max={600} value={limit} onChange={(e) => setLimit(e.target.value)} /></Field>
            <Field label={ta("maxAttempts")}><Input type="number" min={1} max={10} value={attempts} onChange={(e) => setAttempts(e.target.value)} /></Field>
            <label className="flex items-center gap-2 self-end pb-2 text-sm">
              <input type="checkbox" checked={shuffle} onChange={(e) => setShuffle(e.target.checked)} />
              {ta("shuffle")}
            </label>
          </div>
          <fieldset className="flex flex-wrap gap-4 text-sm">
            <legend className="mb-1 font-medium text-slate-700">{ta("source")}</legend>
            <label className="flex items-center gap-2">
              <input type="radio" name="quiz-source" checked={source === "questions"} onChange={() => setSource("questions")} />
              {ta("writeQuestions")}
            </label>
            <label className="flex items-center gap-2">
              <input type="radio" name="quiz-source" checked={source === "bank"} onChange={() => setSource("bank")} />
              {ta("fromBank")}
            </label>
          </fieldset>
          {source === "questions" ? (
            <div className="space-y-3">
              {questions.map((q, index) => (
                <QuestionEditor key={index} index={index} value={q} onChange={(next) => updateQuestion(index, next)} onRemove={() => setQuestions(questions.filter((_, i) => i !== index))} />
              ))}
              <div className="flex flex-wrap items-center gap-3">
                <Button variant="secondary" onClick={() => setQuestions([...questions, emptyQuestion()])}>{t("addQuestion")}</Button>
                <span className="text-xs text-slate-500">{ta("totalPoints", { n: questions.length, points: quizTotal })}</span>
              </div>
            </div>
          ) : (
            <div className="space-y-3">
              {!courseId ? (
                <p className="text-sm text-slate-500">{ta("noBanks")}</p>
              ) : (
                <Query query={banks}>
                  {(data) =>
                    data.items.length ? (
                      <div className="grid gap-3 sm:grid-cols-2">
                        <Field label={ta("bank")}>
                          <Select value={bankId} onChange={(e) => setBankId(e.target.value)}>
                            <option value="">{ta("chooseBank")}</option>
                            {data.items.map((b) => <option key={b.id} value={b.id}>{b.title} ({ta("questionCount", { n: b.question_count })})</option>)}
                          </Select>
                        </Field>
                        <Field label={ta("drawCount")} hint={ta("drawHint")}><Input type="number" min={1} max={200} value={count} onChange={(e) => setCount(e.target.value)} /></Field>
                        <Field label={tq("difficulty")}>
                          <Select value={difficulty} onChange={(e) => setDifficulty(e.target.value)}>
                            <option value="">{ta("anyDifficulty")}</option>
                            {(["easy", "medium", "hard"] as const).map((d) => <option key={d} value={d}>{tq(`levels.${d}`)}</option>)}
                          </Select>
                        </Field>
                        <Field label={tq("tags")} hint={ta("tagsFilterHint")}><Input value={tags} onChange={(e) => setTags(e.target.value)} /></Field>
                      </div>
                    ) : (
                      <p className="text-sm text-slate-500">{ta("noBanks")}</p>
                    )
                  }
                </Query>
              )}
              <p className="text-xs text-slate-500">{ta("bankHint")}</p>
            </div>
          )}
        </div>
      )}

      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={publish} onChange={(e) => setPublish(e.target.checked)} />
        {ta("publishNow")}
      </label>
      {!datesOk && !!due && <Notice tone="amber">{ta("datesInvalid")}</Notice>}
      <ErrorBox error={create.error} />
      <Button busy={create.isPending} disabled={!title.trim() || !datesOk || !quizOk} onClick={() => create.mutate()}>
        {publish ? t("publish") : ta("saveDraft")}
      </Button>
    </div>
  );
}

function AssessmentPanel({ assessment, onClose }: { assessment: AssessmentRow; onClose: () => void }) {
  const t = useTranslations("instructor.assessments");
  const ta = useTranslations("teach.assess");
  const tq = useTranslations("teach.question");
  const tf = useTranslations("platform.files");
  const fmt = useFmt();
  const [grading, setGrading] = useState<string | null>(null);
  const [showQuestions, setShowQuestions] = useState(false);
  const detail = useQuery({ queryKey: ["assessment", assessment.id], queryFn: () => api<AssessmentDetail>(`/assessments/${assessment.id}`) });
  const submissions = useQuery({
    queryKey: ["submissions", assessment.id],
    queryFn: () => api<Items<SubmissionRow> & { max_points: string }>(`/assessments/${assessment.id}/submissions`),
  });
  return (
    <Card title={assessment.title} actions={<Button variant="ghost" onClick={onClose}>{ta("closePanel")}</Button>}>
      <Query query={detail}>
        {(a) => (
          <div className="mb-4 space-y-2">
            <div className="flex flex-wrap gap-2 text-xs">
              <Badge>{ta("maxPointsN", { n: fmt.number(a.max_points) })}</Badge>
              {a.type === "quiz" && (
                <>
                  <Badge>{ta("attemptsN", { n: a.max_attempts })}</Badge>
                  <Badge>{a.time_limit_minutes ? ta("limitN", { n: a.time_limit_minutes }) : ta("noLimit")}</Badge>
                  {a.shuffle && <Badge>{ta("shuffled")}</Badge>}
                  {a.draw_count && <Badge tone="blue">{ta("drawN", { n: a.draw_count, total: a.questions.length })}</Badge>}
                </>
              )}
              <Badge tone="blue">{ta(`releases.${a.results_release === "immediate" || a.results_release === "manual" ? a.results_release : "after_close"}`)}</Badge>
            </div>
            {a.instructions && <p className="whitespace-pre-line text-sm text-slate-600">{a.instructions}</p>}
            {a.type === "quiz" && (
              <div>
                <Button variant="ghost" className="!px-0" onClick={() => setShowQuestions(!showQuestions)}>
                  {showQuestions ? ta("hideQuestions") : ta("showQuestions", { n: a.questions.length })}
                </Button>
                {showQuestions && (
                  <ol className="mt-2 space-y-2 text-sm">
                    {a.questions.map((q, i) => (
                      <li key={q.id} className="rounded-md border border-slate-100 p-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-medium">{i + 1}.</span>
                          <Badge>{tq(`types.${q.type}`)}</Badge>
                          <span className="text-xs text-slate-500">{ta("pointsN", { n: fmt.number(q.points) })}</span>
                        </div>
                        <p className="mt-1 whitespace-pre-line">{q.prompt}</p>
                        {q.options && <ul className="ms-4 list-disc text-xs text-slate-600">{q.options.map((o, j) => <li key={j}>{o}</li>)}</ul>}
                        <p className="mt-1 text-xs"><span className="text-slate-500">{ta("correctAnswer")}: </span><AnswerText type={q.type} options={q.options} answer={q.correct_answer} /></p>
                        {q.explanation && <p className="mt-1 text-xs text-slate-500">{q.explanation}</p>}
                      </li>
                    ))}
                  </ol>
                )}
              </div>
            )}
          </div>
        )}
      </Query>
      <h3 className="mb-2 text-sm font-semibold">{t("submissions")}</h3>
      <Query query={submissions}>
        {(data) => (
          <Table
            head={[t("student"), ta("attempt"), t("submittedAt"), t("score"), ta("manualScore"), ta("feedback"), t("status"), ""]}
            empty={!data.items.length}
          >
            {data.items.map((s) => (
              <tr key={s.id}>
                <Td>{fmt.name(s.full_name_en, s.full_name_ar)}<div className="text-xs text-slate-500" dir="ltr">{s.student_number}</div></Td>
                <Td>{s.attempt}</Td>
                <Td>
                  {fmt.dateTime(s.submitted_at)} {s.late && <Badge tone="amber">{t("late")}</Badge>}
                  {s.files?.length > 0 && <div className="mt-1"><Badge tone="blue">{tf("count", { n: s.files.length })}</Badge></div>}
                </Td>
                <Td>{fmt.number(s.auto_score)}</Td>
                <Td>{s.manual_score === null ? "—" : `${fmt.number(s.manual_score)} / ${fmt.number(data.max_points)}`}</Td>
                <Td><span className="line-clamp-2 text-xs">{s.feedback ?? "—"}</span></Td>
                <Td><StatusBadge status={s.status} /></Td>
                <Td className="text-end"><Button variant="secondary" onClick={() => setGrading(s.id)}>{ta("grade")}</Button></Td>
              </tr>
            ))}
          </Table>
        )}
      </Query>
      <Modal title={ta("gradeTitle")} open={!!grading} onClose={() => setGrading(null)}>
        {grading && <GradeForm key={grading} submissionId={grading} assessmentId={assessment.id} onDone={() => setGrading(null)} />}
      </Modal>
    </Card>
  );
}

function GradeForm({ submissionId, assessmentId, onDone }: { submissionId: string; assessmentId: string; onDone: () => void }) {
  const ta = useTranslations("teach.assess");
  const tq = useTranslations("teach.question");
  const fmt = useFmt();
  const client = useQueryClient();
  const detail = useQuery({ queryKey: ["submission", submissionId], queryFn: () => api<SubmissionDetail>(`/submissions/${submissionId}`) });
  const [score, setScore] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const grade = useMutation({
    mutationFn: (body: { score: number; feedback: string | null }) => api(`/submissions/${submissionId}/grade`, { method: "PUT", body }),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["submissions", assessmentId] });
      client.invalidateQueries({ queryKey: ["submission", submissionId] });
      client.invalidateQueries({ queryKey: ["gradebook"] });
      onDone();
    },
  });
  return (
    <Query query={detail}>
      {(s) => {
        const max = Number(s.max_points);
        const scoreValue = score ?? (s.manual_score ?? s.auto_score ?? "");
        const feedbackValue = feedback ?? s.feedback ?? "";
        const parsed = num(scoreValue);
        const valid = parsed !== null && parsed >= 0 && parsed <= max;
        const text = s.answers && typeof s.answers.text === "string" ? s.answers.text : null;
        return (
          <div className="space-y-4">
            <div className="text-sm">
              <div className="font-medium">{fmt.name(s.full_name_en, s.full_name_ar)}</div>
              <div className="text-slate-600">{s.assessment_title} · {ta("attemptN", { n: s.attempt })} · {fmt.dateTime(s.submitted_at)}</div>
            </div>
            {s.assessment_type === "quiz" ? (
              <ol className="space-y-2 text-sm">
                {(s.questions ?? []).map((q, i) => {
                  const earned = Number(q.earned);
                  const full = earned >= Number(q.points);
                  return (
                    <li key={q.id} className="rounded-md border border-slate-200 p-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-medium">{i + 1}. {tq(`types.${q.type}`)}</span>
                        <Badge tone={full ? "green" : earned > 0 ? "amber" : "red"}>{ta("earned", { earned: fmt.number(earned), points: fmt.number(q.points) })}</Badge>
                      </div>
                      <p className="mt-1 whitespace-pre-line">{q.prompt}</p>
                      <dl className="mt-2 grid gap-1 text-xs sm:grid-cols-2">
                        <div><dt className="text-slate-500">{ta("given")}</dt><dd><AnswerText type={q.type} options={q.options} answer={q.given} /></dd></div>
                        <div><dt className="text-slate-500">{ta("correctAnswer")}</dt><dd><AnswerText type={q.type} options={q.options} answer={q.correct_answer} /></dd></div>
                      </dl>
                    </li>
                  );
                })}
                {!s.questions?.length && <li className="text-slate-500">{ta("noAnswers")}</li>}
              </ol>
            ) : (
              <div className="space-y-3">
                {(text || !s.files?.length) && (
                  <div>
                    <h3 className="mb-1 text-sm font-medium">{ta("studentAnswer")}</h3>
                    <p className="max-h-72 overflow-y-auto whitespace-pre-wrap rounded-md border border-slate-200 bg-slate-50 p-3 text-sm">{text || ta("noAnswers")}</p>
                  </div>
                )}
                <SubmissionFiles files={s.files} heading />
              </div>
            )}
            {s.auto_score !== null && <p className="text-xs text-slate-500">{ta("autoScoreN", { n: fmt.number(s.auto_score), max: fmt.number(max) })}</p>}
            <Field label={ta("scoreOutOf", { max: fmt.number(max) })} hint={s.assessment_type === "quiz" ? ta("overrideHint") : undefined}>
              <Input type="number" min={0} max={max} step="0.25" value={scoreValue} onChange={(e) => setScore(e.target.value)} className="!w-32" />
            </Field>
            <Field label={ta("feedback")}>
              <Textarea rows={4} maxLength={10000} value={feedbackValue} onChange={(e) => setFeedback(e.target.value)} />
            </Field>
            {!valid && scoreValue !== "" && <Notice tone="amber">{ta("scoreRange", { max: fmt.number(max) })}</Notice>}
            <ErrorBox error={grade.error} />
            <Button busy={grade.isPending} disabled={!valid} onClick={() => grade.mutate({ score: parsed ?? 0, feedback: feedbackValue.trim() || null })}>{ta("saveGrade")}</Button>
          </div>
        );
      }}
    </Query>
  );
}
