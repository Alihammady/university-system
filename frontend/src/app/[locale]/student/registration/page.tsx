"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { CourseName, Meetings, StatusBadge } from "@/components/academic";
import { Badge, Button, Card, ErrorBox, Input, Notice, PageHeader, Query, Select, Table, Td } from "@/components/ui";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";
import type { Items, Page, Section } from "@/lib/types";

type Registration = {
  semester: { id: string; code: string; name_en: string; name_ar: string; open: boolean; opens_at: string | null; closes_at: string | null };
  enrolled: Section[];
  waitlisted: Section[];
  credits: number;
  min_credits: number;
  max_credits: number;
  holds: { id: string; type: string; reason: string }[];
};
type Department = { id: string; code: string; name_en: string; name_ar: string };

export default function RegistrationPage() {
  const t = useTranslations("student.registration");
  const fmt = useFmt();
  const client = useQueryClient();
  const [q, setQ] = useState("");
  const [department, setDepartment] = useState("");
  const [cursor, setCursor] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const registration = useQuery({ queryKey: ["registration"], queryFn: () => api<Registration>("/me/registration") });
  const departments = useQuery({ queryKey: ["departments"], queryFn: () => api<Items<Department>>("/departments") });
  const semesterId = registration.data?.semester.id;
  const sections = useQuery({
    queryKey: ["sections", semesterId, q, department, cursor],
    queryFn: () => api<Page<Section>>("/sections", { query: { semester_id: semesterId, q, department_id: department, cursor, limit: 25 } }),
    enabled: !!semesterId,
  });
  const refresh = () => {
    client.invalidateQueries({ queryKey: ["registration"] });
    client.invalidateQueries({ queryKey: ["sections"] });
    client.invalidateQueries({ queryKey: ["schedule"] });
  };
  const enroll = useMutation({
    mutationFn: (args: { section: Section; waitlist: boolean }) =>
      api<{ result: string; position?: number; course_code: string }>("/enrollments", {
        method: "POST",
        idempotent: true,
        body: { section_id: args.section.id, join_waitlist: args.waitlist },
      }),
    onSuccess: (result) => {
      setMessage(result.result === "waitlisted" ? t("waitlisted", { course: result.course_code, position: result.position ?? 0 }) : t("enrolled", { course: result.course_code }));
      refresh();
    },
  });
  const drop = useMutation({
    mutationFn: (enrollmentId: string) => api(`/enrollments/${enrollmentId}`, { method: "DELETE" }),
    onSuccess: () => {
      setMessage(t("dropped"));
      refresh();
    },
  });
  const leave = useMutation({
    mutationFn: (sectionId: string) => api(`/sections/${sectionId}/waitlist`, { method: "DELETE" }),
    onSuccess: refresh,
  });
  const enrolledIds = new Set(registration.data?.enrolled.map((s) => s.id));
  const waitlistedIds = new Set(registration.data?.waitlisted.map((s) => s.id));

  return (
    <div className="space-y-6">
      <Query query={registration}>
        {(reg) => (
          <>
            <PageHeader
              title={t("title", { semester: fmt.name(reg.semester.name_en, reg.semester.name_ar) })}
              subtitle={reg.semester.opens_at ? t("window", { opens: fmt.dateTime(reg.semester.opens_at), closes: fmt.dateTime(reg.semester.closes_at) }) : undefined}
              actions={<Badge tone={reg.semester.open ? "green" : "red"}>{reg.semester.open ? t("open") : t("closed")}</Badge>}
            />
            {reg.holds.length > 0 && (
              <Notice tone="amber">
                <strong>{t("holds")}</strong> {reg.holds.map((h) => h.reason).join(" · ")}
              </Notice>
            )}
            {message && <Notice>{message}</Notice>}
            <ErrorBox error={enroll.error || drop.error || leave.error} />
            <Card title={t("myCourses")} actions={<span className="text-sm text-slate-600">{t("credits", { credits: reg.credits, min: reg.min_credits, max: reg.max_credits })}</span>}>
              <Table head={[t("course"), t("section"), t("meetings"), t("creditsCol"), ""]} empty={!reg.enrolled.length && !reg.waitlisted.length}>
                {reg.enrolled.map((s) => (
                  <tr key={s.id}>
                    <Td><CourseName code={s.course_code} en={s.title_en} ar={s.title_ar} /></Td>
                    <Td>{s.section_code}</Td>
                    <Td><Meetings meetings={s.meetings} /></Td>
                    <Td>{s.credits}</Td>
                    <Td className="text-end">
                      <Button variant="secondary" busy={drop.isPending && drop.variables === s.enrollment_id} onClick={() => s.enrollment_id && drop.mutate(s.enrollment_id)}>
                        {t("drop")}
                      </Button>
                    </Td>
                  </tr>
                ))}
                {reg.waitlisted.map((s) => (
                  <tr key={s.id}>
                    <Td><CourseName code={s.course_code} en={s.title_en} ar={s.title_ar} /></Td>
                    <Td>{s.section_code}</Td>
                    <Td><StatusBadge status="waitlisted" /> {t("position", { n: s.position ?? 0 })}</Td>
                    <Td>{s.credits}</Td>
                    <Td className="text-end">
                      <Button variant="secondary" onClick={() => leave.mutate(s.id)}>{t("leaveWaitlist")}</Button>
                    </Td>
                  </tr>
                ))}
              </Table>
            </Card>
          </>
        )}
      </Query>
      <Card title={t("findSections")}>
        <div className="mb-4 grid gap-3 sm:grid-cols-3">
          <Input placeholder={t("search")} value={q} onChange={(e) => { setQ(e.target.value); setCursor(null); }} />
          <Select value={department} onChange={(e) => { setDepartment(e.target.value); setCursor(null); }}>
            <option value="">{t("allDepartments")}</option>
            {departments.data?.items.map((d) => (
              <option key={d.id} value={d.id}>{d.code} — {fmt.name(d.name_en, d.name_ar)}</option>
            ))}
          </Select>
        </div>
        <Query query={sections}>
          {(data) => (
            <>
              <Table head={[t("course"), t("section"), t("instructor"), t("meetings"), t("seats"), ""]} empty={!data.items.length}>
                {data.items.map((s) => {
                  const full = s.enrolled_count >= s.capacity;
                  const mine = enrolledIds.has(s.id) || waitlistedIds.has(s.id);
                  return (
                    <tr key={s.id}>
                      <Td>
                        <CourseName code={s.course_code} en={s.title_en} ar={s.title_ar} />
                        <div className="text-xs text-slate-500">{t("creditsN", { n: s.credits })}</div>
                      </Td>
                      <Td>{s.section_code}</Td>
                      <Td>{s.instructor_names ?? "—"}</Td>
                      <Td><Meetings meetings={s.meetings} /></Td>
                      <Td>
                        {s.enrolled_count}/{s.capacity}
                        {full && <div><Badge tone="amber">{t("full")}{s.waitlist_count ? ` · ${t("waiting", { n: s.waitlist_count })}` : ""}</Badge></div>}
                      </Td>
                      <Td className="text-end">
                        {mine ? (
                          <StatusBadge status={enrolledIds.has(s.id) ? "enrolled" : "waitlisted"} />
                        ) : (
                          <Button
                            variant={full ? "secondary" : "primary"}
                            busy={enroll.isPending && enroll.variables?.section.id === s.id}
                            onClick={() => { setMessage(null); enroll.mutate({ section: s, waitlist: full }); }}
                          >
                            {full ? t("joinWaitlist") : t("enroll")}
                          </Button>
                        )}
                      </Td>
                    </tr>
                  );
                })}
              </Table>
              <div className="mt-3 flex justify-end gap-2">
                {cursor && <Button variant="secondary" onClick={() => setCursor(null)}>{t("first")}</Button>}
                {data.next_cursor && <Button variant="secondary" onClick={() => setCursor(data.next_cursor)}>{t("next")}</Button>}
              </div>
            </>
          )}
        </Query>
      </Card>
    </div>
  );
}
