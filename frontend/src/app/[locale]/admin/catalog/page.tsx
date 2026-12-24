"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { CourseName, Meetings, StatusBadge } from "@/components/academic";
import { Button, Card, ErrorBox, Field, Input, Modal, Notice, PageHeader, Query, Select, Table, Tabs, Td } from "@/components/ui";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";
import { can, useMe } from "@/lib/session";
import type { Items, Page, Section } from "@/lib/types";

type Course = { id: string; code: string; title_en: string; title_ar: string | null; credits: number; department_code: string; prerequisites: string | null };
type Semester = { id: string; code: string; name_en: string; name_ar: string; status: string; starts_on: string; ends_on: string; registration_open: boolean };
type Option = { id: string; code: string; name_en: string; name_ar: string };
type Instructor = { id: string; full_name_en: string; department_code: string | null };
type Room = { id: string; code: string; capacity: number };
type Tab = "sections" | "courses" | "semesters";

export default function CatalogPage() {
  const t = useTranslations("admin.catalog");
  const tw = useTranslations("weekday");
  const fmt = useFmt();
  const me = useMe();
  const client = useQueryClient();
  const writable = can(me.data, "catalog:write");
  const [tab, setTab] = useState<Tab>("sections");
  const [semesterId, setSemesterId] = useState("");
  const [q, setQ] = useState("");
  const [cursor, setCursor] = useState<string | null>(null);
  const semesters = useQuery({ queryKey: ["semesters"], queryFn: () => api<Items<Semester>>("/semesters") });
  const departments = useQuery({ queryKey: ["departments"], queryFn: () => api<Items<Option>>("/departments") });
  const courses = useQuery({ queryKey: ["courses", q], queryFn: () => api<Items<Course>>("/courses", { query: { q } }) });
  const activeSemester = semesterId || semesters.data?.items.find((s) => s.status === "active")?.id || "";
  const sections = useQuery({
    queryKey: ["catalog-sections", activeSemester, q, cursor],
    queryFn: () => api<Page<Section>>("/sections", { query: { semester_id: activeSemester, q, cursor, limit: 25 } }),
    enabled: !!activeSemester,
  });
  const instructors = useQuery({ queryKey: ["instructors"], queryFn: () => api<Items<Instructor>>("/instructors"), enabled: writable });
  const rooms = useQuery({ queryKey: ["rooms"], queryFn: () => api<Items<Room>>("/rooms"), enabled: writable });

  const [courseOpen, setCourseOpen] = useState(false);
  const [course, setCourse] = useState({ department_id: "", code: "", title_en: "", title_ar: "", credits: "3", prerequisite: "" });
  const createCourse = useMutation({
    mutationFn: () => api("/courses", { method: "POST", body: { department_id: course.department_id, code: course.code.toUpperCase(), title_en: course.title_en, title_ar: course.title_ar || null, credits: Number(course.credits), prerequisite_course_ids: course.prerequisite ? [course.prerequisite] : [] } }),
    onSuccess: () => { setCourseOpen(false); client.invalidateQueries({ queryKey: ["courses"] }); },
  });

  const [sectionOpen, setSectionOpen] = useState(false);
  const blankMeeting = { weekday: "1", start_time: "09:30", end_time: "10:45", room_id: "" };
  const [section, setSection] = useState({ course_id: "", semester_id: "", section_code: "01", capacity: "40", instructor_user_id: "", meetings: [blankMeeting, { ...blankMeeting, weekday: "3" }] });
  const createSection = useMutation({
    mutationFn: () => api("/sections", { method: "POST", body: {
      course_id: section.course_id, semester_id: section.semester_id || activeSemester, section_code: section.section_code, capacity: Number(section.capacity),
      instructor_user_id: section.instructor_user_id || null,
      meetings: section.meetings.map((m) => ({ weekday: Number(m.weekday), start_time: m.start_time, end_time: m.end_time, room_id: m.room_id || null })),
    } }),
    onSuccess: () => { setSectionOpen(false); client.invalidateQueries({ queryKey: ["catalog-sections"] }); },
  });
  const setSemesterStatus = useMutation({
    mutationFn: (args: { id: string; status: string }) => api(`/semesters/${args.id}`, { method: "PATCH", body: args }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["semesters"] }),
  });

  return (
    <div>
      <PageHeader title={t("title")} subtitle={t("subtitle")} />
      <Tabs<Tab> active={tab} onChange={setTab} tabs={(["sections", "courses", "semesters"] as Tab[]).map((key) => ({ key, label: t(`tabs.${key}`) }))} />
      {tab === "sections" && (
        <Card title={t("sections")} actions={writable && <Button onClick={() => setSectionOpen(true)}>{t("newSection")}</Button>}>
          <div className="mb-4 grid gap-3 sm:grid-cols-3">
            <Select value={activeSemester} onChange={(e) => { setSemesterId(e.target.value); setCursor(null); }}>
              {semesters.data?.items.map((s) => <option key={s.id} value={s.id}>{fmt.name(s.name_en, s.name_ar)}</option>)}
            </Select>
            <Input placeholder={t("search")} value={q} onChange={(e) => { setQ(e.target.value); setCursor(null); }} />
          </div>
          <Query query={sections}>
            {(data) => (
              <>
                <Table head={[t("course"), t("section"), t("instructor"), t("meetings"), t("seats"), t("status")]} empty={!data.items.length}>
                  {data.items.map((s) => (
                    <tr key={s.id}>
                      <Td><CourseName code={s.course_code} en={s.title_en} ar={s.title_ar} /></Td>
                      <Td>{s.section_code}</Td>
                      <Td>{s.instructor_names ?? "—"}</Td>
                      <Td><Meetings meetings={s.meetings} /></Td>
                      <Td>{s.enrolled_count}/{s.capacity}{s.waitlist_count > 0 && ` (+${s.waitlist_count})`}</Td>
                      <Td><StatusBadge status={s.status} /></Td>
                    </tr>
                  ))}
                </Table>
                <div className="mt-3 flex justify-end gap-2">
                  {cursor && <Button variant="secondary" onClick={() => setCursor(null)}>{t("first")}</Button>}
                  {data.next_cursor && <Button variant="secondary" onClick={() => setCursor(data.next_cursor)}>{t("next")}</Button>}
                </div>
              </>
            )}
          </Query>
        </Card>
      )}
      {tab === "courses" && (
        <Card title={t("courses")} actions={writable && <Button onClick={() => setCourseOpen(true)}>{t("newCourse")}</Button>}>
          <Input className="mb-4 max-w-md" placeholder={t("search")} value={q} onChange={(e) => setQ(e.target.value)} />
          <Query query={courses}>
            {(data) => (
              <Table head={[t("course"), t("department"), t("credits"), t("prerequisites")]} empty={!data.items.length}>
                {data.items.map((c) => (
                  <tr key={c.id}>
                    <Td><CourseName code={c.code} en={c.title_en} ar={c.title_ar} /></Td>
                    <Td>{c.department_code}</Td>
                    <Td>{c.credits}</Td>
                    <Td><span dir="ltr">{c.prerequisites ?? "—"}</span></Td>
                  </tr>
                ))}
              </Table>
            )}
          </Query>
        </Card>
      )}
      {tab === "semesters" && (
        <Card title={t("semesters")}>
          <ErrorBox error={setSemesterStatus.error} />
          <Query query={semesters}>
            {(data) => (
              <Table head={[t("semester"), t("dates"), t("registration"), t("status"), ""]}>
                {data.items.map((s) => (
                  <tr key={s.id}>
                    <Td>{fmt.name(s.name_en, s.name_ar)} <span className="text-xs text-slate-500" dir="ltr">{s.code}</span></Td>
                    <Td>{fmt.date(s.starts_on)} – {fmt.date(s.ends_on)}</Td>
                    <Td>{s.registration_open ? <StatusBadge status="open" /> : "—"}</Td>
                    <Td><StatusBadge status={s.status} /></Td>
                    <Td className="text-end">
                      {writable && s.status !== "active" && (
                        <Button variant="secondary" onClick={() => setSemesterStatus.mutate({ id: s.id, status: s.status === "planned" ? "active" : "planned" })}>
                          {s.status === "planned" ? t("activate") : t("reopen")}
                        </Button>
                      )}
                    </Td>
                  </tr>
                ))}
              </Table>
            )}
          </Query>
        </Card>
      )}
      <Modal title={t("newCourse")} open={courseOpen} onClose={() => setCourseOpen(false)}>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label={t("department")}>
            <Select value={course.department_id} onChange={(e) => setCourse({ ...course, department_id: e.target.value })}>
              <option value="">—</option>
              {departments.data?.items.map((d) => <option key={d.id} value={d.id}>{d.code}</option>)}
            </Select>
          </Field>
          <Field label={t("code")} hint="CS305"><Input value={course.code} onChange={(e) => setCourse({ ...course, code: e.target.value })} dir="ltr" /></Field>
          <Field label={t("titleEn")}><Input value={course.title_en} onChange={(e) => setCourse({ ...course, title_en: e.target.value })} /></Field>
          <Field label={t("titleAr")}><Input value={course.title_ar} onChange={(e) => setCourse({ ...course, title_ar: e.target.value })} dir="rtl" /></Field>
          <Field label={t("credits")}><Input type="number" min={0} max={12} value={course.credits} onChange={(e) => setCourse({ ...course, credits: e.target.value })} /></Field>
          <Field label={t("prerequisite")}>
            <Select value={course.prerequisite} onChange={(e) => setCourse({ ...course, prerequisite: e.target.value })}>
              <option value="">—</option>
              {courses.data?.items.map((c) => <option key={c.id} value={c.id}>{c.code}</option>)}
            </Select>
          </Field>
        </div>
        <div className="mt-3"><ErrorBox error={createCourse.error} /></div>
        <Button className="mt-3" busy={createCourse.isPending} disabled={!course.department_id || !course.code || !course.title_en} onClick={() => createCourse.mutate()}>{t("create")}</Button>
      </Modal>
      <Modal title={t("newSection")} open={sectionOpen} onClose={() => setSectionOpen(false)}>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label={t("course")}>
            <Select value={section.course_id} onChange={(e) => setSection({ ...section, course_id: e.target.value })}>
              <option value="">—</option>
              {courses.data?.items.map((c) => <option key={c.id} value={c.id}>{c.code} — {fmt.name(c.title_en, c.title_ar)}</option>)}
            </Select>
          </Field>
          <Field label={t("semester")}>
            <Select value={section.semester_id || activeSemester} onChange={(e) => setSection({ ...section, semester_id: e.target.value })}>
              {semesters.data?.items.filter((s) => s.status !== "closed").map((s) => <option key={s.id} value={s.id}>{fmt.name(s.name_en, s.name_ar)}</option>)}
            </Select>
          </Field>
          <Field label={t("section")}><Input value={section.section_code} onChange={(e) => setSection({ ...section, section_code: e.target.value.toUpperCase() })} /></Field>
          <Field label={t("capacity")}><Input type="number" min={1} value={section.capacity} onChange={(e) => setSection({ ...section, capacity: e.target.value })} /></Field>
          <Field label={t("instructor")}>
            <Select value={section.instructor_user_id} onChange={(e) => setSection({ ...section, instructor_user_id: e.target.value })}>
              <option value="">—</option>
              {instructors.data?.items.map((i) => <option key={i.id} value={i.id}>{i.department_code} · {i.full_name_en}</option>)}
            </Select>
          </Field>
        </div>
        <h3 className="mb-2 mt-4 text-sm font-medium">{t("meetings")}</h3>
        {section.meetings.map((m, index) => (
          <div key={index} className="mb-2 grid grid-cols-2 gap-2 sm:grid-cols-4">
            <Select value={m.weekday} onChange={(e) => setSection({ ...section, meetings: section.meetings.map((x, i) => (i === index ? { ...x, weekday: e.target.value } : x)) })}>
              {[1, 2, 3, 4, 5, 6, 7].map((d) => <option key={d} value={d}>{tw(String(d))}</option>)}
            </Select>
            <Input type="time" value={m.start_time} onChange={(e) => setSection({ ...section, meetings: section.meetings.map((x, i) => (i === index ? { ...x, start_time: e.target.value } : x)) })} />
            <Input type="time" value={m.end_time} onChange={(e) => setSection({ ...section, meetings: section.meetings.map((x, i) => (i === index ? { ...x, end_time: e.target.value } : x)) })} />
            <Select value={m.room_id} onChange={(e) => setSection({ ...section, meetings: section.meetings.map((x, i) => (i === index ? { ...x, room_id: e.target.value } : x)) })}>
              <option value="">{t("noRoom")}</option>
              {rooms.data?.items.map((r) => <option key={r.id} value={r.id}>{r.code} ({r.capacity})</option>)}
            </Select>
          </div>
        ))}
        <div className="mt-3"><ErrorBox error={createSection.error} /></div>
        {createSection.isSuccess && <Notice>{t("sectionCreated")}</Notice>}
        <Button className="mt-3" busy={createSection.isPending} disabled={!section.course_id} onClick={() => createSection.mutate()}>{t("create")}</Button>
      </Modal>
    </div>
  );
}
