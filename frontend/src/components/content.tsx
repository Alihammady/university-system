"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";
import type { Items } from "@/lib/types";
import { Badge, Button, Card, ErrorBox, Query } from "./ui";
import { Icon } from "./icons";

// --- Shared course data (GET /me/courses) ----------------------------------------------------

export type MyCourse = {
  section_id: string;
  section_code: string;
  course_code: string;
  course_title_en: string;
  course_title_ar: string | null;
  credits: number;
  semester_code: string;
  enrollment_id: string | null;
  teaching: boolean;
  instructor_names: string | null;
  module_count: number;
  next_due_at: string | null;
  required_items?: number;
  completed_items?: number;
  progress_pct?: number;
};

export function useMyCourses() {
  return useQuery({ queryKey: ["my-courses"], queryFn: () => api<Items<MyCourse>>("/me/courses") });
}

export function ProgressBar({ pct, label }: { pct: number; label: string }) {
  const value = Math.max(0, Math.min(100, Math.round(pct)));
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={value}
      className="h-2 w-full overflow-hidden rounded-full bg-slate-100"
    >
      <div className="h-full rounded-full bg-brand-600 transition-all" style={{ width: `${value}%` }} />
    </div>
  );
}

export function CourseCard({ course }: { course: MyCourse }) {
  const t = useTranslations("learn.courses");
  const fmt = useFmt();
  const pct = course.progress_pct ?? 0;
  return (
    <li className="course-tile flex flex-col rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <Link href={`/student/courses/${course.section_id}`} className="group">
        <div className="course-cover" aria-hidden>
          <Icon name="courses" className="h-7 w-7" />
        </div>
        <div className="text-xs text-slate-500" dir="ltr">
          {course.course_code} · {course.section_code}
        </div>
        <div className="mt-0.5 font-semibold text-slate-900 group-hover:text-brand-700">
          {fmt.name(course.course_title_en, course.course_title_ar)}
        </div>
      </Link>
      <div className="mt-1 text-xs text-slate-600">
        {t("instructors")}: {course.instructor_names ?? "—"}
      </div>
      <div className="mt-3">
        <div className="mb-1 flex items-center justify-between text-xs text-slate-600">
          <span>{t("progress")}</span>
          <span>
            {fmt.pct(pct)} · {t("itemsDone", { done: course.completed_items ?? 0, total: course.required_items ?? 0 })}
          </span>
        </div>
        <ProgressBar pct={pct} label={t("progressOf", { course: course.course_code })} />
      </div>
      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600">
        <span>
          {t("nextDue")}: {course.next_due_at ? fmt.dateTime(course.next_due_at) : t("noneDue")}
        </span>
        <Link href={`/student/courses/${course.section_id}`} className="font-medium text-brand-700">
          {t("open")}
        </Link>
      </div>
    </li>
  );
}

// --- Modules (GET /sections/{id}/modules) ----------------------------------------------------

export type ModuleItem = {
  id: string;
  module_id: string;
  kind: "page" | "link" | "video" | "material" | "assessment";
  title: string;
  body: string | null;
  url: string | null;
  material_id: string | null;
  assessment_id: string | null;
  required: boolean;
  estimated_minutes: number | null;
  position: number;
  assessment_type: string | null;
  assessment_due_at: string | null;
  assessment_status: string | null;
  material_title: string | null;
  material_kind: "link" | "text" | "file" | null;
  material_url: string | null;
  material_body: string | null;
  completed_at: string | null;
  last_viewed_at: string | null;
  submitted: boolean;
  done: boolean;
};

export type CourseModule = {
  id: string;
  title: string;
  description: string | null;
  position: number;
  status: string;
  unlock_at: string | null;
  published_at: string | null;
  locked: boolean;
  items: ModuleItem[];
};

export type ModulesResponse = {
  is_instructor: boolean;
  modules: CourseModule[];
  progress?: { required_items: number; completed_items: number; progress_pct: number };
};

export function useModules(sectionId: string) {
  return useQuery({
    queryKey: ["modules", sectionId],
    queryFn: () => api<ModulesResponse>(`/sections/${sectionId}/modules`),
  });
}

const KIND_ICONS: Record<ModuleItem["kind"], string> = {
  page: "📄",
  link: "🔗",
  video: "▶",
  material: "📎",
  assessment: "📝",
};

export function ModuleList({ sectionId }: { sectionId: string }) {
  const t = useTranslations("learn.content");
  const modules = useModules(sectionId);
  return (
    <Query query={modules}>
      {(data) =>
        data.modules.length ? (
          <ol className="space-y-4">
            {data.modules.map((module, index) => (
              <ModuleCard key={module.id} module={module} index={index + 1} sectionId={sectionId} student={!data.is_instructor} />
            ))}
          </ol>
        ) : (
          <p className="text-sm text-slate-500">{t("noModules")}</p>
        )
      }
    </Query>
  );
}

function ModuleCard({ module, index, sectionId, student }: { module: CourseModule; index: number; sectionId: string; student: boolean }) {
  const t = useTranslations("learn.content");
  const fmt = useFmt();
  const required = module.items.filter((i) => i.required);
  const done = required.filter((i) => i.done).length;
  return (
    <li>
      <Card
        title={
          <span>
            <span className="text-slate-500">{t("moduleN", { n: index })}</span> · {module.title}
          </span>
        }
        actions={
          module.locked ? (
            <Badge tone="amber">{t("lockedUntil", { date: fmt.dateTime(module.unlock_at) })}</Badge>
          ) : required.length ? (
            <Badge tone={done === required.length ? "green" : "gray"}>{t("itemsDone", { done, total: required.length })}</Badge>
          ) : undefined
        }
      >
        {module.description && <p className="mb-3 whitespace-pre-wrap text-sm text-slate-700">{module.description}</p>}
        {module.locked ? (
          <p className="text-sm text-slate-500">{t("lockedNote", { date: fmt.dateTime(module.unlock_at) })}</p>
        ) : module.items.length ? (
          <ul className="divide-y divide-slate-100">
            {module.items.map((item) => (
              <ItemRow key={item.id} item={item} sectionId={sectionId} student={student} />
            ))}
          </ul>
        ) : (
          <p className="text-sm text-slate-500">{t("noItems")}</p>
        )}
      </Card>
    </li>
  );
}

function ItemRow({ item, sectionId, student }: { item: ModuleItem; sectionId: string; student: boolean }) {
  const t = useTranslations("learn.content");
  const fmt = useFmt();
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const progress = useMutation({
    mutationFn: (completed: boolean) =>
      api<{ item_id: string; completed: boolean; progress_pct: number }>(`/module-items/${item.id}/progress`, {
        method: "POST",
        body: { completed },
      }),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["modules", sectionId] });
      client.invalidateQueries({ queryKey: ["my-courses"] });
    },
  });

  const url = item.kind === "material" ? item.material_url : item.url;
  const body = item.kind === "material" ? item.material_body : item.body;
  const expandable = (item.kind === "page" || item.kind === "material") && !!body;
  // Opening an external resource records a view; reading it counts as completing it.
  const openExternal = () => {
    if (student && !item.done) progress.mutate(true);
  };

  let title;
  if (item.kind === "material" && item.material_kind === "file" && item.material_id) {
    const href = `/api/v1/materials/${item.material_id}/download`;
    title = (
      <a
        href={href}
        download
        className="font-medium text-brand-700"
        onClick={async (event) => {
          event.preventDefault();
          openExternal();
          await api("/me").catch(() => null);
          window.location.href = href;
        }}
      >
        {item.title} <span className="text-xs" aria-hidden>↓</span>
      </a>
    );
  } else if (item.kind === "assessment" && item.assessment_id) {
    title = (
      <Link href={`/student/assessments/${item.assessment_id}`} className="font-medium text-brand-700">
        {item.title}
      </Link>
    );
  } else if (url && !expandable) {
    title = (
      <a href={url} target="_blank" rel="noopener noreferrer" className="font-medium text-brand-700" onClick={openExternal}>
        {item.title} <span className="text-xs" aria-hidden>↗</span>
        <span className="sr-only"> ({t("newTab")})</span>
      </a>
    );
  } else if (expandable) {
    title = (
      <button type="button" className="text-start font-medium text-brand-700" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
        {item.title}
      </button>
    );
  } else {
    title = <span className="font-medium">{item.title}</span>;
  }

  return (
    <li className="py-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex min-w-0 items-start gap-2">
          <span aria-hidden className="mt-0.5 w-5 text-center">{KIND_ICONS[item.kind]}</span>
          <div className="min-w-0">
            <div className="text-sm">{title}</div>
            <div className="mt-0.5 flex flex-wrap gap-x-3 gap-y-1 text-xs text-slate-500">
              <span>{t(`kind.${item.kind}`)}</span>
              {item.estimated_minutes && <span>{t("minutes", { n: item.estimated_minutes })}</span>}
              {!item.required && <span>{t("optional")}</span>}
              {item.kind === "assessment" && item.assessment_due_at && <span>{t("due", { date: fmt.dateTime(item.assessment_due_at) })}</span>}
            </div>
          </div>
        </div>
        <div className="flex items-center gap-2">
          {item.done ? (
            <Badge tone="green">
              <span aria-hidden>✓ </span>
              {item.kind === "assessment" ? t("submitted") : t("done")}
            </Badge>
          ) : item.kind === "assessment" ? (
            <Badge tone="gray">{t("notSubmitted")}</Badge>
          ) : null}
          {student && item.kind !== "assessment" && (
            <Button variant="secondary" className="px-2 py-1 text-xs" busy={progress.isPending} onClick={() => progress.mutate(!item.done)}>
              {item.done ? t("markNotComplete") : t("markComplete")}
            </Button>
          )}
        </div>
      </div>
      {expandable && open && (
        <div className="mt-3 rounded-md border border-slate-100 bg-slate-50 p-3">
          <p className="whitespace-pre-wrap text-sm text-slate-800">{body}</p>
          {url && (
            <a href={url} target="_blank" rel="noopener noreferrer" className="mt-2 inline-block text-sm text-brand-700" onClick={openExternal}>
              {t("openLink")} ↗
            </a>
          )}
        </div>
      )}
      {progress.error ? <div className="mt-2"><ErrorBox error={progress.error} /></div> : null}
    </li>
  );
}
