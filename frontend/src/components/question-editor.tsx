"use client";

// One quiz or bank question of any type (ADR-026), with the answer editor for its type.
// Answer shapes sent to the API: mcq -> option index; multi_select -> list of indexes;
// true_false -> boolean; short_answer -> list of accepted strings; numeric -> {value, tolerance}.

import { useTranslations } from "next-intl";
import { Badge, Button, Field, Input, Select, Textarea } from "@/components/ui";

export const QUESTION_TYPES = ["mcq", "multi_select", "true_false", "short_answer", "numeric"] as const;
export type QuestionType = (typeof QUESTION_TYPES)[number];
export const DIFFICULTIES = ["easy", "medium", "hard"] as const;
export type Difficulty = (typeof DIFFICULTIES)[number];

export type QuestionDraft = {
  type: QuestionType;
  prompt: string;
  options: string[];
  /** Indexes of the correct options (one for mcq). */
  correct: number[];
  truth: boolean;
  accepted: string[];
  value: string;
  tolerance: string;
  points: string;
  explanation: string;
  difficulty: Difficulty;
  /** Comma-separated tags (bank questions). */
  tags: string;
};

/** A question as the API returns it (quiz or bank). */
export type ApiQuestion = {
  id?: string;
  type: QuestionType;
  prompt: string;
  options: string[] | null;
  correct_answer: unknown;
  points: string | number;
  explanation?: string | null;
  difficulty?: Difficulty;
  tags?: string[] | null;
};

export function emptyQuestion(type: QuestionType = "mcq"): QuestionDraft {
  return {
    type,
    prompt: "",
    options: ["", "", ""],
    correct: [0],
    truth: true,
    accepted: [""],
    value: "",
    tolerance: "0",
    points: "1",
    explanation: "",
    difficulty: "medium",
    tags: "",
  };
}

export function fromApi(q: ApiQuestion): QuestionDraft {
  const draft = { ...emptyQuestion(q.type), prompt: q.prompt, points: String(Number(q.points)), explanation: q.explanation ?? "" };
  if (q.difficulty) draft.difficulty = q.difficulty;
  draft.tags = (q.tags ?? []).join(", ");
  const answer = q.correct_answer;
  if (q.type === "mcq" || q.type === "multi_select") {
    draft.options = q.options?.length ? [...q.options] : ["", ""];
    draft.correct = Array.isArray(answer) ? answer.map(Number) : typeof answer === "number" ? [answer] : [];
  } else if (q.type === "true_false") {
    draft.truth = answer === true;
  } else if (q.type === "short_answer") {
    draft.accepted = Array.isArray(answer) ? answer.map(String) : typeof answer === "string" ? [answer] : [""];
  } else if (q.type === "numeric") {
    const a = (answer ?? {}) as { value?: number; tolerance?: number };
    draft.value = typeof answer === "number" ? String(answer) : a.value === undefined ? "" : String(a.value);
    draft.tolerance = a.tolerance === undefined ? "0" : String(a.tolerance);
  }
  return draft;
}

/** The API body for a question (QuestionBody, plus difficulty/tags for a bank question). */
export function toBody(d: QuestionDraft, bank = false) {
  const choice = d.type === "mcq" || d.type === "multi_select";
  const correct_answer =
    d.type === "mcq" ? d.correct[0] ?? 0
    : d.type === "multi_select" ? [...d.correct].sort((a, b) => a - b)
    : d.type === "true_false" ? d.truth
    : d.type === "short_answer" ? d.accepted.map((a) => a.trim()).filter(Boolean)
    : { value: Number(d.value), tolerance: Number(d.tolerance || 0) };
  const body: Record<string, unknown> = {
    type: d.type,
    prompt: d.prompt.trim(),
    options: choice ? d.options.map((o) => o.trim()) : null,
    correct_answer,
    points: Number(d.points),
    explanation: d.explanation.trim() || null,
  };
  if (bank) {
    body.difficulty = d.difficulty;
    body.tags = d.tags.split(",").map((t) => t.trim().toLowerCase()).filter(Boolean);
  }
  return body;
}

/** The first problem with a draft as a teach.question.errors.* key, or null when it is complete. */
export function problemOf(d: QuestionDraft): string | null {
  if (!d.prompt.trim()) return "prompt";
  const points = Number(d.points);
  if (!d.points || Number.isNaN(points) || points <= 0 || points > 100) return "points";
  if (d.type === "mcq" || d.type === "multi_select") {
    if (d.options.length < 2 || d.options.some((o) => !o.trim())) return "options";
    if (!d.correct.length || d.correct.some((i) => i >= d.options.length)) return "correct";
  }
  if (d.type === "short_answer" && !d.accepted.some((a) => a.trim())) return "accepted";
  if (d.type === "numeric") {
    if (d.value.trim() === "" || Number.isNaN(Number(d.value))) return "value";
    if (Number.isNaN(Number(d.tolerance || 0)) || Number(d.tolerance || 0) < 0) return "tolerance";
  }
  return null;
}

export function QuestionEditor({
  value,
  onChange,
  onRemove,
  index,
  bankFields = false,
}: {
  value: QuestionDraft;
  onChange: (next: QuestionDraft) => void;
  onRemove?: () => void;
  index?: number;
  bankFields?: boolean;
}) {
  const t = useTranslations("teach.question");
  const d = value;
  const set = (patch: Partial<QuestionDraft>) => onChange({ ...d, ...patch });
  const choice = d.type === "mcq" || d.type === "multi_select";
  const problem = problemOf(d);
  const changeType = (type: QuestionType) => {
    const patch: Partial<QuestionDraft> = { type };
    if (type === "mcq") patch.correct = d.correct.slice(0, 1).length ? d.correct.slice(0, 1) : [0];
    if ((type === "mcq" || type === "multi_select") && d.options.length < 2) patch.options = ["", ""];
    set(patch);
  };
  const toggleCorrect = (i: number) => {
    if (d.type === "mcq") return set({ correct: [i] });
    set({ correct: d.correct.includes(i) ? d.correct.filter((c) => c !== i) : [...d.correct, i] });
  };
  const removeOption = (i: number) =>
    set({
      options: d.options.filter((_, j) => j !== i),
      correct: d.correct.filter((c) => c !== i).map((c) => (c > i ? c - 1 : c)),
    });
  return (
    <fieldset className="space-y-3 rounded-md border border-slate-200 p-3">
      <legend className="px-1 text-sm font-medium text-slate-700">
        {index === undefined ? t("question") : t("numbered", { n: index + 1 })}
      </legend>
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label={t("type")}>
          <Select value={d.type} onChange={(e) => changeType(e.target.value as QuestionType)}>
            {QUESTION_TYPES.map((type) => <option key={type} value={type}>{t(`types.${type}`)}</option>)}
          </Select>
        </Field>
        <Field label={t("points")}>
          <Input type="number" min={0.5} max={100} step="0.5" value={d.points} onChange={(e) => set({ points: e.target.value })} />
        </Field>
        {bankFields && (
          <Field label={t("difficulty")}>
            <Select value={d.difficulty} onChange={(e) => set({ difficulty: e.target.value as Difficulty })}>
              {DIFFICULTIES.map((level) => <option key={level} value={level}>{t(`levels.${level}`)}</option>)}
            </Select>
          </Field>
        )}
      </div>
      <Field label={t("prompt")}>
        <Textarea rows={2} value={d.prompt} onChange={(e) => set({ prompt: e.target.value })} />
      </Field>

      {choice && (
        <div className="space-y-2">
          <p className="text-sm font-medium text-slate-700">{d.type === "mcq" ? t("optionsSingle") : t("optionsMulti")}</p>
          {d.options.map((option, i) => (
            <div key={i} className="flex items-center gap-2">
              <input
                type={d.type === "mcq" ? "radio" : "checkbox"}
                checked={d.correct.includes(i)}
                onChange={() => toggleCorrect(i)}
                aria-label={t("markCorrect", { n: i + 1 })}
                className="h-4 w-4 shrink-0"
              />
              <Input
                aria-label={t("option", { n: i + 1 })}
                placeholder={t("option", { n: i + 1 })}
                value={option}
                onChange={(e) => set({ options: d.options.map((o, j) => (j === i ? e.target.value : o)) })}
              />
              <Button variant="ghost" disabled={d.options.length <= 2} onClick={() => removeOption(i)}>{t("removeOption")}</Button>
            </div>
          ))}
          <Button variant="secondary" disabled={d.options.length >= 10} onClick={() => set({ options: [...d.options, ""] })}>{t("addOption")}</Button>
        </div>
      )}

      {d.type === "true_false" && (
        <Field label={t("correctAnswer")}>
          <Select value={String(d.truth)} className="!w-40" onChange={(e) => set({ truth: e.target.value === "true" })}>
            <option value="true">{t("true")}</option>
            <option value="false">{t("false")}</option>
          </Select>
        </Field>
      )}

      {d.type === "short_answer" && (
        <div className="space-y-2">
          <p className="text-sm font-medium text-slate-700">{t("accepted")}</p>
          {d.accepted.map((answer, i) => (
            <div key={i} className="flex items-center gap-2">
              <Input
                aria-label={t("acceptedN", { n: i + 1 })}
                value={answer}
                onChange={(e) => set({ accepted: d.accepted.map((a, j) => (j === i ? e.target.value : a)) })}
              />
              <Button variant="ghost" disabled={d.accepted.length <= 1} onClick={() => set({ accepted: d.accepted.filter((_, j) => j !== i) })}>{t("removeOption")}</Button>
            </div>
          ))}
          <Button variant="secondary" disabled={d.accepted.length >= 20} onClick={() => set({ accepted: [...d.accepted, ""] })}>{t("addAccepted")}</Button>
          <p className="text-xs text-slate-500">{t("acceptedHint")}</p>
        </div>
      )}

      {d.type === "numeric" && (
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label={t("value")}><Input type="number" step="any" dir="ltr" value={d.value} onChange={(e) => set({ value: e.target.value })} /></Field>
          <Field label={t("tolerance")} hint={t("toleranceHint")}>
            <Input type="number" min={0} step="any" dir="ltr" value={d.tolerance} onChange={(e) => set({ tolerance: e.target.value })} />
          </Field>
        </div>
      )}

      <Field label={t("explanation")} hint={t("explanationHint")}>
        <Textarea rows={2} value={d.explanation} onChange={(e) => set({ explanation: e.target.value })} />
      </Field>
      {bankFields && (
        <Field label={t("tags")} hint={t("tagsHint")}>
          <Input value={d.tags} onChange={(e) => set({ tags: e.target.value })} />
        </Field>
      )}
      <div className="flex flex-wrap items-center justify-between gap-2">
        {problem ? <Badge tone="amber">{t(`errors.${problem}`)}</Badge> : <Badge tone="green">{t("complete")}</Badge>}
        {onRemove && <Button variant="ghost" onClick={onRemove}>{t("remove")}</Button>}
      </div>
    </fieldset>
  );
}

/** A readable rendering of an answer (correct or given) for a question. Plain text, never HTML. */
export function AnswerText({ type, options, answer }: { type: string; options: string[] | null; answer: unknown }) {
  const t = useTranslations("teach.question");
  if (answer === null || answer === undefined || answer === "") return <span className="text-slate-500">{t("noAnswer")}</span>;
  const option = (i: unknown) => (typeof i === "number" && options?.[i] !== undefined ? options[i] : String(i));
  if (type === "mcq") return <span>{option(answer)}</span>;
  if (type === "multi_select") {
    const list = Array.isArray(answer) ? answer : [answer];
    return <span>{list.length ? list.map(option).join(" · ") : t("noAnswer")}</span>;
  }
  if (type === "true_false") return <span>{answer === true || answer === "true" ? t("true") : t("false")}</span>;
  if (type === "short_answer") return <span>{Array.isArray(answer) ? answer.join(" · ") : String(answer)}</span>;
  if (type === "numeric") {
    if (typeof answer === "object") {
      const a = answer as { value?: number; tolerance?: number };
      return <span dir="ltr">{a.value}{a.tolerance ? ` ± ${a.tolerance}` : ""}</span>;
    }
    return <span dir="ltr">{String(answer)}</span>;
  }
  return <span>{typeof answer === "string" ? answer : JSON.stringify(answer)}</span>;
}
