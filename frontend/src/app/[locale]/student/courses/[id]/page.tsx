"use client";

import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useParams } from "next/navigation";
import { useState } from "react";
import { StatusBadge } from "@/components/academic";
import { ModuleList, ProgressBar, useModules, useMyCourses } from "@/components/content";
import { ForumPanel } from "@/components/forum";
import { Badge, Card, PageHeader, Query, Table, Tabs, Td } from "@/components/ui";
import { Link } from "@/i18n/routing";
import { FileLink } from "@/components/files";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";
import type { Items } from "@/lib/types";

type Assessment = {
  id: string;
  section_id: string;
  type: string;
  title: string;
  due_at: string | null;
  max_points: string;
  max_attempts: number;
  submission_status: string | null;
  score: string | null;
  has_feedback: boolean;
};
type Material = { id: string; title: string; kind: "link" | "text" | "file"; url: string | null; body: string | null; language: string | null; published_at: string | null; filename: string | null; size_bytes: number | null };
type Announcement = { id: string; section_id: string | null; title_en: string | null; title_ar: string | null; body_en: string | null; body_ar: string | null; published_at: string };

type Tab = "content" | "assessments" | "discussions" | "resources";

export default function CoursePage() {
  const { id } = useParams<{ id: string }>();
  const t = useTranslations("learn.course");
  const tc = useTranslations("learn.courses");
  const fmt = useFmt();
  const [tab, setTab] = useState<Tab>("content");
  const courses = useMyCourses();
  const modules = useModules(id);
  const course = courses.data?.items.find((c) => c.section_id === id);
  const progress = modules.data?.progress;
  const pct = progress?.progress_pct ?? course?.progress_pct ?? 0;

  return (
    <div className="space-y-4">
      <Link href="/student/courses" className="text-sm text-brand-700">← {t("back")}</Link>
      <PageHeader
        title={
          course ? (
            <>
              <span dir="ltr">{course.course_code}</span> · {fmt.name(course.course_title_en, course.course_title_ar)}
            </>
          ) : (
            t("title")
          )
        }
        subtitle={course ? `${t("section", { code: course.section_code })} · ${course.semester_code} · ${tc("instructors")}: ${course.instructor_names ?? "—"}` : undefined}
      />
      <Card>
        <div className="mb-1 flex flex-wrap items-center justify-between gap-2 text-sm text-slate-700">
          <span className="font-medium">{tc("progress")}</span>
          <span>
            {fmt.pct(pct)} · {tc("itemsDone", { done: progress?.completed_items ?? course?.completed_items ?? 0, total: progress?.required_items ?? course?.required_items ?? 0 })}
          </span>
        </div>
        <ProgressBar pct={pct} label={tc("progress")} />
      </Card>
      <Tabs<Tab>
        tabs={[
          { key: "content", label: t("tabs.content") },
          { key: "assessments", label: t("tabs.assessments") },
          { key: "discussions", label: t("tabs.discussions") },
          { key: "resources", label: t("tabs.resources") },
        ]}
        active={tab}
        onChange={setTab}
      />
      <div role="tabpanel">
        {tab === "content" && <ModuleList sectionId={id} />}
        {tab === "assessments" && <CourseAssessments sectionId={id} />}
        {tab === "discussions" && <ForumPanel sectionId={id} />}
        {tab === "resources" && <Resources sectionId={id} />}
      </div>
    </div>
  );
}

function CourseAssessments({ sectionId }: { sectionId: string }) {
  const t = useTranslations("learn.course");
  const ta = useTranslations("student.assessments");
  const ts = useTranslations("status");
  const fmt = useFmt();
  const list = useQuery({ queryKey: ["assessments"], queryFn: () => api<Items<Assessment>>("/me/assessments") });
  return (
    <Card>
      <Query query={list}>
        {(data) => {
          const items = data.items.filter((a) => a.section_id === sectionId);
          return (
            <Table head={[ta("titleCol"), ta("type"), ta("due"), ta("status"), ta("score")]} empty={!items.length}>
              {items.map((a) => {
                const submitted = a.submission_status && a.submission_status !== "in_progress";
                const overdue = !submitted && a.due_at && new Date(a.due_at) < new Date();
                return (
                  <tr key={a.id}>
                    <Td>
                      <Link className="font-medium text-brand-700" href={`/student/assessments/${a.id}`}>{a.title}</Link>
                    </Td>
                    <Td>{ts.has(a.type) ? ts(a.type) : a.type}</Td>
                    <Td>{fmt.dateTime(a.due_at)}</Td>
                    <Td>
                      <span className="flex flex-wrap gap-1">
                        {a.submission_status ? <StatusBadge status={a.submission_status} /> : overdue ? <StatusBadge status="expired" /> : <StatusBadge status="open" />}
                        {a.has_feedback && <Badge tone="blue">{t("feedback")}</Badge>}
                      </span>
                    </Td>
                    <Td>{a.score !== null ? `${fmt.number(a.score)} / ${fmt.number(a.max_points)}` : "—"}</Td>
                  </tr>
                );
              })}
            </Table>
          );
        }}
      </Query>
    </Card>
  );
}

function Resources({ sectionId }: { sectionId: string }) {
  const t = useTranslations("learn.course");
  const fmt = useFmt();
  const materials = useQuery({ queryKey: ["materials", sectionId], queryFn: () => api<Items<Material>>(`/sections/${sectionId}/materials`) });
  const announcements = useQuery({ queryKey: ["announcements"], queryFn: () => api<Items<Announcement>>("/me/announcements") });
  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <Card title={t("announcements")}>
        <Query query={announcements}>
          {(data) => {
            const items = data.items.filter((a) => a.section_id === sectionId);
            return items.length ? (
              <ul className="space-y-4">
                {items.map((a) => (
                  <li key={a.id} className="text-sm">
                    <div className="font-medium">{fmt.name(a.title_en, a.title_ar)}</div>
                    <p className="whitespace-pre-wrap text-slate-700">{fmt.name(a.body_en, a.body_ar)}</p>
                    <div className="text-xs text-slate-400">{fmt.dateTime(a.published_at)}</div>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-slate-500">{t("noAnnouncements")}</p>
            );
          }}
        </Query>
      </Card>
      <Card title={t("materials")}>
        <Query query={materials}>
          {(data) =>
            data.items.length ? (
              <ul className="space-y-4">
                {data.items.map((m) => (
                  <li key={m.id} className="text-sm">
                    {m.kind === "file" ? (
                      <FileLink id={m.id} title={m.title} filename={m.filename} size={m.size_bytes} />
                    ) : m.kind === "link" && m.url ? (
                      <a href={m.url} target="_blank" rel="noopener noreferrer" className="font-medium text-brand-700">
                        {m.title} <span aria-hidden>↗</span>
                      </a>
                    ) : (
                      <div className="font-medium">{m.title}</div>
                    )}
                    {m.body && <p className="mt-1 whitespace-pre-wrap text-slate-700">{m.body}</p>}
                    <div className="text-xs text-slate-400">{fmt.dateTime(m.published_at)}</div>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-slate-500">{t("noMaterials")}</p>
            )
          }
        </Query>
      </Card>
    </div>
  );
}
