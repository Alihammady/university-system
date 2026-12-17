"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Button, Card, ErrorBox, Notice, PageHeader, Query, Textarea } from "@/components/ui";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";

type Question = { id: string; type: "mcq" | "true_false"; prompt: string; options: string[] | null; points: string };
type Assessment = { id: string; type: string; title: string; instructions: string | null; opens_at: string | null; due_at: string | null; max_points: string; time_limit_minutes: number | null; course_code: string; questions: Question[] };
type Result = { status: string; late: boolean; score: string | null; max_points: string };

export default function AssessmentPage() {
  const { id } = useParams<{ id: string }>();
  const t = useTranslations("student.assessment");
  const fmt = useFmt();
  const client = useQueryClient();
  const assessment = useQuery({ queryKey: ["assessment", id], queryFn: () => api<Assessment>(`/assessments/${id}`) });
  const [answers, setAnswers] = useState<Record<string, number | boolean>>({});
  const [text, setText] = useState("");
  const [startedAt] = useState(() => Date.now());
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  const submit = useMutation({
    mutationFn: (body: object) => api<Result>(`/assessments/${id}/submissions`, { method: "POST", body, idempotent: true }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["assessments"] }),
  });

  return (
    <div className="space-y-4">
      <Link href="/student/assessments" className="text-sm text-brand-700">← {t("back")}</Link>
      <Query query={assessment}>
        {(a) => {
          const limitMs = a.time_limit_minutes ? a.time_limit_minutes * 60_000 : null;
          const remaining = limitMs ? Math.max(0, limitMs - (now - startedAt)) : null;
          const closed = (a.due_at && new Date(a.due_at) < new Date()) || remaining === 0;
          return (
            <>
              <PageHeader
                title={`${a.course_code} · ${a.title}`}
                subtitle={t("due", { date: fmt.dateTime(a.due_at), points: fmt.number(a.max_points) })}
                actions={remaining !== null && !submit.isSuccess ? (
                  <span className="rounded-md bg-amber-100 px-3 py-1 font-mono text-sm text-amber-900" aria-live="polite">
                    {t("timeLeft")}: {Math.floor(remaining / 60000)}:{String(Math.floor((remaining % 60000) / 1000)).padStart(2, "0")}
                  </span>
                ) : undefined}
              />
              {a.instructions && <Card><p className="whitespace-pre-wrap text-sm">{a.instructions}</p></Card>}
              {submit.isSuccess ? (
                <Notice>
                  {t("submitted")}
                  {submit.data.late && ` ${t("late")}`}
                  {submit.data.score !== null && ` ${t("score", { score: fmt.number(submit.data.score), max: fmt.number(submit.data.max_points) })}`}
                  {submit.data.score === null && a.type === "quiz" && ` ${t("resultsLater")}`}
                </Notice>
              ) : (
                <Card>
                  {a.type === "quiz" ? (
                    <ol className="space-y-5">
                      {a.questions.map((q, index) => (
                        <li key={q.id}>
                          <fieldset>
                            <legend className="mb-2 font-medium">{index + 1}. {q.prompt} <span className="text-xs text-slate-500">({t("points", { n: fmt.number(q.points) })})</span></legend>
                            <div className="space-y-1">
                              {(q.type === "mcq" ? (q.options ?? []).map((option, i) => [option, i] as const) : ([[t("true"), true], [t("false"), false]] as const)).map(([label, value]) => (
                                <label key={String(value)} className="flex items-center gap-2 text-sm">
                                  <input type="radio" name={q.id} checked={answers[q.id] === value} onChange={() => setAnswers((current) => ({ ...current, [q.id]: value }))} />
                                  {label}
                                </label>
                              ))}
                            </div>
                          </fieldset>
                        </li>
                      ))}
                    </ol>
                  ) : (
                    <Textarea rows={10} value={text} onChange={(e) => setText(e.target.value)} placeholder={t("answerPlaceholder")} />
                  )}
                  <p className="mt-3 text-xs text-slate-500">{t("textOnly")}</p>
                  <div className="mt-4 flex items-center gap-3">
                    <Button
                      busy={submit.isPending}
                      disabled={!!closed || (a.type === "quiz" ? Object.keys(answers).length !== a.questions.length : !text.trim())}
                      onClick={() => submit.mutate(a.type === "quiz" ? { answers } : { text })}
                    >
                      {t("submit")}
                    </Button>
                    {closed && <span className="text-sm text-red-700">{t("closed")}</span>}
                  </div>
                  <div className="mt-3"><ErrorBox error={submit.error} /></div>
                </Card>
              )}
            </>
          );
        }}
      </Query>
    </div>
  );
}
