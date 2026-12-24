"use client";

// Private messaging (ADR-025): an inbox of threads, a conversation view and a "New message" form.
// Students can write to their instructors and staff; the API enforces who may message whom.

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { Badge, Button, Card, ErrorBox, Field, Input, Modal, Notice, PageHeader, Query, Select, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";
import { useMe } from "@/lib/session";
import type { Items } from "@/lib/types";

type Person = { id: string; full_name_en: string; full_name_ar: string | null };
type ThreadSummary = {
  id: string;
  subject: string;
  section_id: string | null;
  course_code: string | null;
  last_message_at: string;
  others: Person[] | null;
  last_body: string | null;
  unread: number;
};
type Message = { id: string; author_user_id: string; body: string; created_at: string; full_name_en: string; full_name_ar: string | null };
type Thread = { id: string; subject: string; section_id: string | null; course_code: string | null; participants: Person[]; messages: Message[] };
type Contact = Person & { email: string; relation: string; section_id: string | null; course_code: string | null };

const POLL_MS = 30_000;

export function MessagesPage() {
  const t = useTranslations("platform.messages");
  const fmt = useFmt();
  const client = useQueryClient();
  const [selected, setSelected] = useState<string | null>(null);
  const [composing, setComposing] = useState(false);
  const [sentNotice, setSentNotice] = useState(false);
  const threads = useQuery({
    queryKey: ["threads"],
    queryFn: () => api<{ unread: number; items: ThreadSummary[] }>("/me/threads"),
    refetchInterval: POLL_MS,
  });
  const refreshInbox = useCallback(() => client.invalidateQueries({ queryKey: ["threads"] }), [client]);
  const names = (people: Person[] | null) => (people ?? []).map((p) => fmt.name(p.full_name_en, p.full_name_ar)).join(", ") || "—";

  return (
    <div>
      <PageHeader
        title={t("title")}
        subtitle={t("subtitle")}
        actions={<Button onClick={() => { setComposing(true); setSentNotice(false); }}>{t("new")}</Button>}
      />
      {sentNotice && <div className="mb-4"><Notice>{t("sent")}</Notice></div>}
      <div className="grid gap-4 lg:grid-cols-3">
        <Card
          title={t("inbox")}
          actions={threads.data && threads.data.unread > 0 ? <Badge tone="blue">{t("unreadTotal", { count: threads.data.unread })}</Badge> : undefined}
          className="lg:col-span-1"
        >
          <Query query={threads}>
            {(data) =>
              data.items.length === 0 ? (
                <p className="py-6 text-center text-sm text-slate-500">{t("noThreads")}</p>
              ) : (
                <ul className="-mx-4 -my-4 divide-y divide-slate-100">
                  {data.items.map((thread) => (
                    <li key={thread.id}>
                      <button
                        type="button"
                        onClick={() => setSelected(thread.id)}
                        aria-current={thread.id === selected ? "true" : undefined}
                        className={`block w-full px-4 py-3 text-start hover:bg-slate-50 ${thread.id === selected ? "bg-brand-50" : ""}`}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <span className={`truncate text-sm ${thread.unread ? "font-semibold text-slate-900" : "font-medium text-slate-800"}`}>{thread.subject}</span>
                          {thread.unread > 0 && <Badge tone="blue">{t("unread", { count: thread.unread })}</Badge>}
                        </div>
                        <div className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-slate-600">
                          <span>{names(thread.others)}</span>
                          {thread.course_code && <Badge>{thread.course_code}</Badge>}
                        </div>
                        {thread.last_body && <p className="mt-1 line-clamp-2 text-xs text-slate-500">{thread.last_body}</p>}
                        <p className="mt-1 text-xs text-slate-400">{fmt.dateTime(thread.last_message_at)}</p>
                      </button>
                    </li>
                  ))}
                </ul>
              )
            }
          </Query>
        </Card>
        <div className="lg:col-span-2">
          {selected ? (
            <Conversation key={selected} id={selected} onRead={refreshInbox} />
          ) : (
            <Card title={t("conversation")}>
              <p className="py-6 text-center text-sm text-slate-500">{t("selectThread")}</p>
            </Card>
          )}
        </div>
      </div>
      <NewMessage
        open={composing}
        onClose={() => setComposing(false)}
        onSent={(id) => {
          setComposing(false);
          setSentNotice(true);
          setSelected(id);
          refreshInbox();
        }}
      />
    </div>
  );
}

function Conversation({ id, onRead }: { id: string; onRead: () => void }) {
  const t = useTranslations("platform.messages");
  const fmt = useFmt();
  const me = useMe();
  const client = useQueryClient();
  const [body, setBody] = useState("");
  const thread = useQuery({ queryKey: ["thread", id], queryFn: () => api<Thread>(`/threads/${id}`), refetchInterval: POLL_MS });
  // Opening a thread marks it read on the server; refresh the inbox counts.
  useEffect(() => {
    if (thread.dataUpdatedAt) onRead();
  }, [thread.dataUpdatedAt, onRead]);
  const send = useMutation({
    mutationFn: () => api(`/threads/${id}/messages`, { method: "POST", body: { body: body.trim() } }),
    onSuccess: () => {
      setBody("");
      client.invalidateQueries({ queryKey: ["thread", id] });
      client.invalidateQueries({ queryKey: ["threads"] });
    },
  });
  function submit(event: FormEvent) {
    event.preventDefault();
    if (body.trim()) send.mutate();
  }

  return (
    <Query query={thread}>
      {(data) => {
        const others = data.participants.filter((p) => p.id !== me.data?.id);
        return (
          <Card
            title={data.subject}
            actions={
              <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600">
                <span>{t("with", { names: others.map((p) => fmt.name(p.full_name_en, p.full_name_ar)).join(", ") || "—" })}</span>
                {data.course_code && <Badge>{data.course_code}</Badge>}
              </div>
            }
          >
            <ol className="max-h-[60vh] space-y-3 overflow-y-auto" aria-label={t("conversation")}>
              {data.messages.map((message) => {
                const own = message.author_user_id === me.data?.id;
                return (
                  <li key={message.id} className={`flex ${own ? "justify-end" : "justify-start"}`}>
                    <div className={`max-w-[85%] rounded-lg px-3 py-2 text-sm ${own ? "bg-brand-600 text-white" : "bg-slate-100 text-slate-900"}`}>
                      <div className={`mb-1 text-xs ${own ? "text-brand-100" : "text-slate-500"}`}>
                        {own ? t("you") : fmt.name(message.full_name_en, message.full_name_ar)} · {fmt.dateTime(message.created_at)}
                      </div>
                      <p className="whitespace-pre-wrap break-words">{message.body}</p>
                    </div>
                  </li>
                );
              })}
            </ol>
            <form onSubmit={submit} className="mt-4 space-y-2 border-t border-slate-100 pt-4">
              <Field label={t("reply")}>
                <Textarea rows={3} maxLength={10000} value={body} onChange={(e) => setBody(e.target.value)} />
              </Field>
              <ErrorBox error={send.error} />
              <Button type="submit" busy={send.isPending} disabled={!body.trim()}>
                {t("send")}
              </Button>
            </form>
          </Card>
        );
      }}
    </Query>
  );
}

function NewMessage({ open, onClose, onSent }: { open: boolean; onClose: () => void; onSent: (id: string) => void }) {
  const t = useTranslations("platform.messages");
  const tr = useTranslations("roles");
  const fmt = useFmt();
  const [q, setQ] = useState("");
  const [course, setCourse] = useState("");
  const [recipient, setRecipient] = useState("");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  // The unfiltered list gives the course filter its options.
  const everyone = useQuery({ queryKey: ["contacts", "", ""], queryFn: () => api<Items<Contact>>("/me/contacts"), enabled: open });
  const contacts = useQuery({
    queryKey: ["contacts", q, course],
    queryFn: () => api<Items<Contact>>("/me/contacts", { query: { q, section_id: course } }),
    enabled: open,
  });
  const courses = useMemo(() => {
    const seen = new Map<string, string>();
    for (const c of everyone.data?.items ?? []) if (c.section_id && c.course_code) seen.set(c.section_id, c.course_code);
    return [...seen.entries()].sort((a, b) => a[1].localeCompare(b[1]));
  }, [everyone.data]);
  const chosen = contacts.data?.items.find((c) => c.id === recipient) ?? everyone.data?.items.find((c) => c.id === recipient);
  const relation = (value: string) => (["student", "instructor", "admin", "registrar", "dept_head"].includes(value) ? tr(value) : value);
  const send = useMutation({
    mutationFn: () =>
      api<{ id: string }>("/threads", {
        method: "POST",
        body: { recipient_user_id: recipient, section_id: course || chosen?.section_id || null, subject: subject.trim(), body: body.trim() },
      }),
    onSuccess: (result) => {
      setRecipient("");
      setSubject("");
      setBody("");
      onSent(result.id);
    },
  });
  function submit(event: FormEvent) {
    event.preventDefault();
    send.mutate();
  }

  return (
    <Modal title={t("new")} open={open} onClose={onClose}>
      <form onSubmit={submit} className="space-y-3">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label={t("searchPeople")}>
            <Input type="search" value={q} placeholder={t("searchPlaceholder")} onChange={(e) => setQ(e.target.value)} />
          </Field>
          <Field label={t("course")}>
            <Select value={course} onChange={(e) => { setCourse(e.target.value); setRecipient(""); }}>
              <option value="">{t("allCourses")}</option>
              {courses.map(([id, code]) => <option key={id} value={id}>{code}</option>)}
            </Select>
          </Field>
        </div>
        <Field label={t("recipient")} hint={t("recipientHint")}>
          <Select value={recipient} required onChange={(e) => setRecipient(e.target.value)}>
            <option value="">{contacts.isLoading ? "…" : t("chooseRecipient")}</option>
            {chosen && !contacts.data?.items.some((c) => c.id === chosen.id) && (
              <option value={chosen.id}>{fmt.name(chosen.full_name_en, chosen.full_name_ar)}</option>
            )}
            {contacts.data?.items.map((c) => (
              <option key={c.id} value={c.id}>
                {fmt.name(c.full_name_en, c.full_name_ar)} — {relation(c.relation)}{c.course_code ? ` (${c.course_code})` : ""}
              </option>
            ))}
          </Select>
        </Field>
        {contacts.data && contacts.data.items.length === 0 && <p className="text-sm text-slate-500">{t("noContacts")}</p>}
        <ErrorBox error={contacts.error} />
        <Field label={t("subject")}>
          <Input value={subject} maxLength={200} required onChange={(e) => setSubject(e.target.value)} />
        </Field>
        <Field label={t("message")}>
          <Textarea rows={5} maxLength={10000} required value={body} onChange={(e) => setBody(e.target.value)} />
        </Field>
        <ErrorBox error={send.error} />
        <Button type="submit" busy={send.isPending} disabled={!recipient || !subject.trim() || !body.trim()}>
          {t("send")}
        </Button>
      </form>
    </Modal>
  );
}
