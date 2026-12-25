"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useParams } from "next/navigation";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { StatusBadge } from "@/components/academic";
import { FilePicker, filesOk, SubmissionFiles, type AttachedFile } from "@/components/files";
import { Badge, Button, Card, ErrorBox, Field, Input, Notice, PageHeader, Query, Table, Td, Textarea } from "@/components/ui";
import { Link } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { useFmt } from "@/lib/format";

type QuestionType = "mcq" | "multi_select" | "true_false" | "short_answer" | "numeric";
type Question = { id: string; type: QuestionType; prompt: string; options: string[] | null; points: string };
type Attempt = {
  id: string;
  attempt: number;
  status: string;
  started_at: string | null;
  submitted_at: string | null;
  deadline_at: string | null;
  score: string | null;
  feedback: string | null;
  graded_at: string | null;
  text?: string | null;
  files?: AttachedFile[];
};
type Assessment = {
  id: string;
  section_id: string;
  type: string;
  title: string;
  instructions: string | null;
  opens_at: string | null;
  due_at: string | null;
  max_points: string;
  max_attempts: number;
  time_limit_minutes: number | null;
  results_release: string | null;
  course_code: string;
  question_count: number;
  attempts: Attempt[];
};
type Started = { id: string; attempt: number; started_at: string; deadline_at: string | null; max_attempts: number; questions: Question[] };
type Result = { id: string; status: string; late: boolean; score: string | null; max_points: string };
type ReviewQuestion = Question & { given: unknown; correct_answer: unknown; explanation: string | null; earned: string };
type Review = { max_points: string; attempts: { attempt: number; score: string | null; feedback: string | null; questions: ReviewQuestion[] }[] };
type Answer = number | number[] | boolean | string;

export default function AssessmentPage() {
  const { id } = useParams<{ id: string }>();
  const t = useTranslations("student.assessment");
  const tl = useTranslations("learn.assessment");
  const fmt = useFmt();
  const client = useQueryClient();
  const assessment = useQuery({ queryKey: ["assessment", id], queryFn: () => api<Assessment>(`/assessments/${id}`) });
  const isQuiz = assessment.data?.type === "quiz";
  const hasSubmitted = !!assessment.data?.attempts.some((a) => a.status !== "in_progress");
  const review = useQuery({
    queryKey: ["assessment-review", id],
    enabled: isQuiz && hasSubmitted,
    retry: false,
    queryFn: async () => {
      try {
        return await api<Review>(`/assessments/${id}/review`);
      } catch (error) {
        if (error instanceof ApiError && error.status === 409) return null;
        throw error;
      }
    },
  });

  const [attempt, setAttempt] = useState<Started | null>(null);
  const [answers, setAnswers] = useState<Record<string, Answer>>({});
  const [text, setText] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [result, setResult] = useState<Result | null>(null);

  const refresh = () => {
    client.invalidateQueries({ queryKey: ["assessment", id] });
    client.invalidateQueries({ queryKey: ["assessment-review", id] });
    client.invalidateQueries({ queryKey: ["assessments"] });
    client.invalidateQueries({ queryKey: ["modules"] });
    client.invalidateQueries({ queryKey: ["my-courses"] });
  };
  const start = useMutation({
    mutationFn: () => api<Started>(`/assessments/${id}/attempts`, { method: "POST" }),
    onSuccess: (data) => {
      setResult(null);
      setAnswers({});
      setAttempt(data);
      client.invalidateQueries({ queryKey: ["assessment", id] });
    },
  });
  const submit = useMutation({
    // Files go to the upload endpoint (multipart, with the optional text); text alone as JSON.
    mutationFn: (body: object | FormData) =>
      api<Result>(body instanceof FormData ? `/assessments/${id}/submissions/upload` : `/assessments/${id}/submissions`, { method: "POST", body, idempotent: isQuiz }),
    onSuccess: (data) => {
      setResult(data);
      setAttempt(null);
      setAnswers({});
      setText("");
      setFiles([]);
      refresh();
    },
  });
  const submitAssignment = () => {
    if (!files.length) return submit.mutate({ text });
    const form = new FormData();
    if (text.trim()) form.append("text", text);
    for (const file of files) form.append("files", file);
    submit.mutate(form);
  };
  const submitQuiz = () => {
    if (!attempt || submit.isPending) return;
    // Every question of the attempt is sent; unanswered ones as null (they earn nothing).
    submit.mutate({ answers: Object.fromEntries(attempt.questions.map((q) => [q.id, answers[q.id] ?? null])) });
  };

  return (
    <div className="space-y-4">
      <Link href="/student/assessments" className="text-sm text-brand-700">← {t("back")}</Link>
      <Query query={assessment}>
        {(a) => {
          const now = new Date();
          const notOpen = !!a.opens_at && new Date(a.opens_at) > now;
          const closed = !!a.due_at && new Date(a.due_at) < now;
          const inProgress = a.attempts.find((x) => x.status === "in_progress");
          const used = a.attempts.length;
          const finished = a.attempts.filter((x) => x.status !== "in_progress");
          const canStart = !notOpen && !closed && (!!inProgress || used < a.max_attempts);
          return (
            <>
              <PageHeader
                title={<><span dir="ltr">{a.course_code}</span> · {a.title}</>}
                subtitle={t("due", { date: fmt.dateTime(a.due_at), points: fmt.number(a.max_points) })}
                actions={attempt?.deadline_at ? <Countdown deadline={attempt.deadline_at} onExpire={submitQuiz} /> : undefined}
              />
              <Card>
                <dl className="grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
                  <Info label={tl("type")} value={<StatusBadge status={a.type} />} />
                  <Info label={tl("opens")} value={fmt.dateTime(a.opens_at)} />
                  <Info label={tl("points")} value={fmt.number(a.max_points)} />
                  <Info label={tl("attempts")} value={tl("attemptsUsed", { used, max: a.max_attempts })} />
                  {isQuiz && <Info label={tl("questions")} value={fmt.number(a.question_count, 0)} />}
                  {isQuiz && <Info label={tl("timeLimit")} value={a.time_limit_minutes ? tl("minutes", { n: a.time_limit_minutes }) : tl("noTimeLimit")} />}
                </dl>
                {a.instructions && <p className="mt-4 whitespace-pre-wrap border-t border-slate-100 pt-4 text-sm">{a.instructions}</p>}
              </Card>

              {result && (
                <Notice>
                  {t("submitted")}
                  {result.late && ` ${t("late")}`}
                  {result.score !== null && ` ${t("score", { score: fmt.number(result.score), max: fmt.number(result.max_points) })}`}
                  {result.score === null && isQuiz && ` ${t("resultsLater")}`}
                </Notice>
              )}

              {isQuiz ? (
                attempt ? (
                  <Card title={tl("attemptN", { n: attempt.attempt })}>
                    <ol className="space-y-5">
                      {attempt.questions.map((q, index) => (
                        <li key={q.id}>
                          <QuestionInput
                            question={q}
                            index={index + 1}
                            value={answers[q.id]}
                            onChange={(value) =>
                              setAnswers((current) => {
                                const next = { ...current };
                                if (value === undefined) delete next[q.id];
                                else next[q.id] = value;
                                return next;
                              })
                            }
                          />
                        </li>
                      ))}
                    </ol>
                    <p className="mt-4 text-xs text-slate-500">
                      {tl("answered", { done: attempt.questions.filter((q) => answers[q.id] !== undefined).length, total: attempt.questions.length })}
                    </p>
                    <div className="mt-3 flex items-center gap-3">
                      <Button busy={submit.isPending} onClick={submitQuiz}>
                        {t("submit")}
                      </Button>
                    </div>
                    <div className="mt-3"><ErrorBox error={submit.error} /></div>
                  </Card>
                ) : (
                  <Card>
                    {canStart ? (
                      <div className="flex flex-wrap items-center gap-3">
                        <Button busy={start.isPending} onClick={() => start.mutate()}>
                          {inProgress ? tl("resume") : tl("start")}
                        </Button>
                        <span className="text-sm text-slate-600">
                          {a.time_limit_minutes ? tl("timerNote", { n: a.time_limit_minutes }) : tl("startNote")}
                        </span>
                      </div>
                    ) : (
                      <p className="text-sm text-slate-600">
                        {notOpen ? tl("notOpen", { date: fmt.dateTime(a.opens_at) }) : closed ? t("closed") : tl("noAttemptsLeft")}
                      </p>
                    )}
                    <div className="mt-3"><ErrorBox error={start.error} /></div>
                  </Card>
                )
              ) : (
                <AssignmentPanel
                  attempts={finished}
                  canSubmit={!notOpen && !closed && used < a.max_attempts}
                  closed={closed}
                  notOpen={notOpen ? fmt.dateTime(a.opens_at) : null}
                  text={text}
                  setText={setText}
                  files={files}
                  setFiles={setFiles}
                  busy={submit.isPending}
                  error={submit.error}
                  onSubmit={submitAssignment}
                />
              )}

              {isQuiz && a.attempts.length > 0 && (
                <Card title={tl("pastAttempts")}>
                  <Table head={[tl("attempt"), tl("submittedAt"), tl("score"), tl("feedback")]}>
                    {a.attempts.map((x) => (
                      <tr key={x.id}>
                        <Td>{x.attempt}</Td>
                        <Td>{x.status === "in_progress" ? <StatusBadge status="in_progress" /> : fmt.dateTime(x.submitted_at)}</Td>
                        <Td>
                          {x.status === "in_progress" ? "—" : x.score !== null ? `${fmt.number(x.score)} / ${fmt.number(a.max_points)}` : <span className="text-slate-500">{tl("releasedLater")}</span>}
                        </Td>
                        <Td>{x.feedback ? <span className="whitespace-pre-wrap">{x.feedback}</span> : "—"}</Td>
                      </tr>
                    ))}
                  </Table>
                </Card>
              )}

              {isQuiz && review.data && review.data.attempts.length > 0 && <ReviewSection review={review.data} />}
              {isQuiz && hasSubmitted && review.data === null && <p className="text-sm text-slate-500">{tl("reviewLater")}</p>}
              <ErrorBox error={review.error} />
            </>
          );
        }}
      </Query>
    </div>
  );
}

function Info({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-slate-500">{label}</dt>
      <dd className="mt-0.5 font-medium text-slate-900">{value}</dd>
    </div>
  );
}

function Countdown({ deadline, onExpire }: { deadline: string; onExpire: () => void }) {
  const t = useTranslations("student.assessment");
  const end = new Date(deadline).getTime();
  const [now, setNow] = useState(() => Date.now());
  const fired = useRef(false);
  const expire = useRef(onExpire);
  useEffect(() => {
    expire.current = onExpire;
  });
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  const remaining = Math.max(0, end - now);
  useEffect(() => {
    if (remaining === 0 && !fired.current) {
      fired.current = true;
      expire.current();
    }
  }, [remaining]);
  const hours = Math.floor(remaining / 3_600_000);
  const minutes = Math.floor((remaining % 3_600_000) / 60_000);
  const seconds = Math.floor((remaining % 60_000) / 1000);
  const clock = `${hours ? `${hours}:` : ""}${hours ? String(minutes).padStart(2, "0") : minutes}:${String(seconds).padStart(2, "0")}`;
  return (
    <span
      className={`rounded-md px-3 py-1 font-mono text-sm ${remaining < 60_000 ? "bg-red-100 text-red-900" : "bg-amber-100 text-amber-900"}`}
      role="timer"
      aria-live={remaining < 60_000 ? "assertive" : "off"}
    >
      {t("timeLeft")}: <span dir="ltr">{clock}</span>
    </span>
  );
}

function QuestionInput({ question: q, index, value, onChange }: { question: Question; index: number; value: Answer | undefined; onChange: (value: Answer | undefined) => void }) {
  const t = useTranslations("student.assessment");
  const tl = useTranslations("learn.assessment");
  const fmt = useFmt();
  const options = q.options ?? [];
  return (
    <fieldset>
      <legend className="mb-2 font-medium">
        {index}. <span className="whitespace-pre-wrap">{q.prompt}</span>{" "}
        <span className="text-xs font-normal text-slate-500">({t("points", { n: fmt.number(q.points) })})</span>
      </legend>
      {q.type === "multi_select" && <p className="mb-1 text-xs text-slate-500">{tl("selectAll")}</p>}
      <div className="space-y-1">
        {q.type === "mcq" &&
          options.map((option, i) => (
            <label key={i} className="flex items-center gap-2 text-sm">
              <input type="radio" name={q.id} checked={value === i} onChange={() => onChange(i)} />
              {option}
            </label>
          ))}
        {q.type === "multi_select" &&
          options.map((option, i) => {
            const chosen = Array.isArray(value) ? value : [];
            return (
              <label key={i} className="flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  name={`${q.id}-${i}`}
                  checked={chosen.includes(i)}
                  onChange={(e) => {
                    const next = e.target.checked ? [...chosen, i].sort((x, y) => x - y) : chosen.filter((x) => x !== i);
                    onChange(next.length ? next : undefined);
                  }}
                />
                {option}
              </label>
            );
          })}
        {q.type === "true_false" &&
          ([[t("true"), true], [t("false"), false]] as const).map(([label, v]) => (
            <label key={String(v)} className="flex items-center gap-2 text-sm">
              <input type="radio" name={q.id} checked={value === v} onChange={() => onChange(v)} />
              {label}
            </label>
          ))}
        {q.type === "short_answer" && (
          <Field label={tl("yourAnswer")}>
            <Input type="text" value={typeof value === "string" ? value : ""} maxLength={500} onChange={(e) => onChange(e.target.value === "" ? undefined : e.target.value)} />
          </Field>
        )}
        {q.type === "numeric" && (
          <Field label={tl("yourAnswer")}>
            <Input
              type="number"
              step="any"
              dir="ltr"
              value={typeof value === "number" ? String(value) : ""}
              onChange={(e) => {
                const n = e.target.valueAsNumber;
                onChange(e.target.value === "" || Number.isNaN(n) ? undefined : n);
              }}
            />
          </Field>
        )}
      </div>
    </fieldset>
  );
}

function AssignmentPanel({
  attempts,
  canSubmit,
  closed,
  notOpen,
  text,
  setText,
  files,
  setFiles,
  busy,
  error,
  onSubmit,
}: {
  attempts: Attempt[];
  canSubmit: boolean;
  closed: boolean;
  notOpen: string | null;
  text: string;
  setText: (value: string) => void;
  files: File[];
  setFiles: (files: File[]) => void;
  busy: boolean;
  error: unknown;
  onSubmit: () => void;
}) {
  const t = useTranslations("student.assessment");
  const tl = useTranslations("learn.assessment");
  const tf = useTranslations("platform.files");
  const fmt = useFmt();
  const ready = (!!text.trim() || files.length > 0) && filesOk(files);
  return (
    <>
      {attempts.map((x) => (
        <Card key={x.id} title={tl("yourSubmission", { n: x.attempt })} actions={<StatusBadge status={x.status} />}>
          <div className="text-xs text-slate-500">{tl("submittedOn", { date: fmt.dateTime(x.submitted_at) })}</div>
          {x.text && <p className="mt-2 whitespace-pre-wrap rounded-md bg-slate-50 p-3 text-sm text-slate-800">{x.text}</p>}
          {!!x.files?.length && <div className="mt-3"><SubmissionFiles files={x.files} /></div>}
          <div className="mt-3 grid gap-3 text-sm sm:grid-cols-2">
            <div>
              <div className="text-xs text-slate-500">{tl("score")}</div>
              <div className="font-medium">{x.score !== null ? fmt.number(x.score) : tl("notGraded")}</div>
            </div>
            <div>
              <div className="text-xs text-slate-500">{tl("feedback")}</div>
              <div className="whitespace-pre-wrap">{x.feedback ?? "—"}</div>
            </div>
          </div>
        </Card>
      ))}
      {canSubmit ? (
        <Card title={attempts.length ? tl("resubmit") : undefined}>
          <Field label={tl("yourAnswer")}>
            <Textarea rows={10} value={text} maxLength={20000} onChange={(e) => setText(e.target.value)} placeholder={t("answerPlaceholder")} />
          </Field>
          <div className="mt-4">
            <FilePicker files={files} onChange={setFiles} />
          </div>
          <p className="mt-3 text-xs text-slate-500">{tf("answerOrFiles")}</p>
          <div className="mt-4 flex items-center gap-3">
            <Button busy={busy} disabled={!ready} onClick={onSubmit}>
              {t("submit")}
            </Button>
          </div>
          <div className="mt-3"><ErrorBox error={error} /></div>
        </Card>
      ) : (
        !attempts.length && (
          <Card>
            <p className="text-sm text-slate-600">{notOpen ? tl("notOpen", { date: notOpen }) : closed ? t("closed") : tl("noAttemptsLeft")}</p>
          </Card>
        )
      )}
    </>
  );
}

function ReviewSection({ review }: { review: Review }) {
  const tl = useTranslations("learn.assessment");
  const t = useTranslations("student.assessment");
  const fmt = useFmt();
  const show = (q: ReviewQuestion, value: unknown, correct: boolean): string => {
    if (value === null || value === undefined) return tl("noAnswer");
    const options = q.options ?? [];
    switch (q.type) {
      case "mcq":
        return typeof value === "number" ? options[value] ?? String(value) : String(value);
      case "multi_select":
        return Array.isArray(value) ? value.map((i) => (typeof i === "number" ? options[i] ?? String(i) : String(i))).join(", ") : String(value);
      case "true_false":
        return value === true ? t("true") : value === false ? t("false") : String(value);
      case "short_answer":
        return Array.isArray(value) ? value.join(" / ") : String(value);
      case "numeric":
        if (correct && value && typeof value === "object" && "value" in value) {
          const v = value as { value: number; tolerance?: number };
          return v.tolerance ? `${fmt.number(v.value, 6)} ± ${fmt.number(v.tolerance, 6)}` : fmt.number(v.value, 6);
        }
        return typeof value === "number" ? fmt.number(value, 6) : String(value);
      default:
        return String(value);
    }
  };
  return (
    <Card title={tl("review")}>
      <div className="space-y-6">
        {review.attempts.map((attempt) => (
          <section key={attempt.attempt}>
            <h3 className="mb-2 text-sm font-semibold text-slate-800">
              {tl("attemptN", { n: attempt.attempt })} · {tl("score")}: {attempt.score !== null ? `${fmt.number(attempt.score)} / ${fmt.number(review.max_points)}` : "—"}
            </h3>
            <ol className="space-y-3">
              {attempt.questions.map((q, i) => {
                const earned = Number(q.earned);
                const full = earned >= Number(q.points);
                return (
                  <li key={q.id} className="rounded-md border border-slate-200 p-3 text-sm">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="font-medium">
                        {i + 1}. <span className="whitespace-pre-wrap">{q.prompt}</span>
                      </div>
                      <Badge tone={full ? "green" : earned > 0 ? "amber" : "red"}>
                        {tl("earned", { earned: fmt.number(q.earned), points: fmt.number(q.points) })}
                      </Badge>
                    </div>
                    <dl className="mt-2 grid gap-2 sm:grid-cols-2">
                      <div>
                        <dt className="text-xs text-slate-500">{tl("yourAnswer")}</dt>
                        <dd>{show(q, q.given, false)}</dd>
                      </div>
                      <div>
                        <dt className="text-xs text-slate-500">{tl("correctAnswer")}</dt>
                        <dd>{show(q, q.correct_answer, true)}</dd>
                      </div>
                    </dl>
                    {q.explanation && (
                      <p className="mt-2 whitespace-pre-wrap rounded bg-slate-50 p-2 text-slate-700">
                        <span className="font-medium">{tl("explanation")}: </span>
                        {q.explanation}
                      </p>
                    )}
                  </li>
                );
              })}
            </ol>
            {attempt.feedback && <p className="mt-2 whitespace-pre-wrap text-sm text-slate-700"><span className="font-medium">{tl("feedback")}: </span>{attempt.feedback}</p>}
          </section>
        ))}
      </div>
    </Card>
  );
}
