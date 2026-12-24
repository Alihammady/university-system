"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";
import { useMe } from "@/lib/session";
import { Badge, Button, ErrorBox, Field, Input, Query, Textarea } from "./ui";

type Topic = {
  id: string;
  title: string;
  pinned: boolean;
  locked: boolean;
  post_count: number;
  last_post_at: string | null;
  created_at: string;
  author_user_id: string;
  author_name_en: string;
  author_name_ar: string | null;
  by_instructor: boolean;
};
type Forum = { can_moderate: boolean; items: Topic[] };
type Post = {
  id: string;
  parent_post_id: string | null;
  author_user_id: string;
  created_at: string;
  edited_at: string | null;
  removed: boolean;
  body: string | null;
  author_name_en: string;
  author_name_ar: string | null;
  by_instructor: boolean;
};
type TopicDetail = {
  id: string;
  section_id: string;
  title: string;
  body: string;
  pinned: boolean;
  locked: boolean;
  author_user_id: string;
  author_name_en: string;
  author_name_ar: string | null;
  created_at: string;
  can_moderate: boolean;
  posts: Post[];
};

/** Discussion forum of one course offering: topic list, new topic, topic view with replies. */
export function ForumPanel({ sectionId }: { sectionId: string }) {
  const [topicId, setTopicId] = useState<string | null>(null);
  return topicId ? (
    <TopicView sectionId={sectionId} topicId={topicId} onBack={() => setTopicId(null)} />
  ) : (
    <TopicList sectionId={sectionId} onOpen={setTopicId} />
  );
}

function TopicList({ sectionId, onOpen }: { sectionId: string; onOpen: (id: string) => void }) {
  const t = useTranslations("forum");
  const fmt = useFmt();
  const client = useQueryClient();
  const forum = useQuery({ queryKey: ["forum", sectionId], queryFn: () => api<Forum>(`/sections/${sectionId}/forum`) });
  const [composing, setComposing] = useState(false);
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const create = useMutation({
    mutationFn: () => api<{ id: string }>(`/sections/${sectionId}/forum`, { method: "POST", body: { title: title.trim(), body: body.trim() } }),
    onSuccess: (data) => {
      setTitle("");
      setBody("");
      setComposing(false);
      client.invalidateQueries({ queryKey: ["forum", sectionId] });
      onOpen(data.id);
    },
  });
  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (title.trim() && body.trim()) create.mutate();
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-base font-semibold text-slate-900">{t("title")}</h2>
        {!composing && <Button onClick={() => setComposing(true)}>{t("newTopic")}</Button>}
      </div>
      {composing && (
        <form onSubmit={onSubmit} className="space-y-3 rounded-lg border border-slate-200 bg-white p-4">
          <Field label={t("topicTitle")}>
            <Input value={title} maxLength={200} required onChange={(e) => setTitle(e.target.value)} />
          </Field>
          <Field label={t("topicBody")}>
            <Textarea rows={5} value={body} maxLength={20000} required onChange={(e) => setBody(e.target.value)} />
          </Field>
          <ErrorBox error={create.error} />
          <div className="flex gap-2">
            <Button type="submit" busy={create.isPending} disabled={!title.trim() || !body.trim()}>
              {t("post")}
            </Button>
            <Button type="button" variant="secondary" onClick={() => setComposing(false)}>
              {t("cancel")}
            </Button>
          </div>
        </form>
      )}
      <Query query={forum}>
        {(data) =>
          data.items.length ? (
            <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200 bg-white">
              {data.items.map((topic) => (
                <li key={topic.id} className="flex flex-wrap items-start justify-between gap-2 px-4 py-3">
                  <div className="min-w-0">
                    <button type="button" className="text-start font-medium text-brand-700 hover:underline" onClick={() => onOpen(topic.id)}>
                      {topic.title}
                    </button>
                    <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-500">
                      {topic.pinned && <Badge tone="blue">{t("pinned")}</Badge>}
                      {topic.locked && <Badge tone="amber">{t("locked")}</Badge>}
                      <span>{fmt.name(topic.author_name_en, topic.author_name_ar)}</span>
                      {topic.by_instructor && <Badge tone="green">{t("instructor")}</Badge>}
                    </div>
                  </div>
                  <div className="text-end text-xs text-slate-500">
                    <div>{t("posts", { n: topic.post_count })}</div>
                    <div>{t("lastActivity", { date: fmt.dateTime(topic.last_post_at ?? topic.created_at) })}</div>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-slate-500">{t("noTopics")}</p>
          )
        }
      </Query>
    </div>
  );
}

function TopicView({ sectionId, topicId, onBack }: { sectionId: string; topicId: string; onBack: () => void }) {
  const t = useTranslations("forum");
  const fmt = useFmt();
  const me = useMe();
  const client = useQueryClient();
  const topic = useQuery({ queryKey: ["forum-topic", topicId], queryFn: () => api<TopicDetail>(`/forum-topics/${topicId}`) });
  const [reply, setReply] = useState("");
  const [replyTo, setReplyTo] = useState<string | null>(null);
  const [replyToText, setReplyToText] = useState("");
  const refresh = () => {
    client.invalidateQueries({ queryKey: ["forum-topic", topicId] });
    client.invalidateQueries({ queryKey: ["forum", sectionId] });
  };
  const post = useMutation({
    mutationFn: (vars: { body: string; parent_post_id: string | null }) =>
      api(`/forum-topics/${topicId}/posts`, { method: "POST", body: { body: vars.body, parent_post_id: vars.parent_post_id ?? undefined } }),
    onSuccess: (_data, vars) => {
      if (vars.parent_post_id) {
        setReplyTo(null);
        setReplyToText("");
      } else {
        setReply("");
      }
      refresh();
    },
  });
  const remove = useMutation({
    mutationFn: (postId: string) => api(`/forum-posts/${postId}`, { method: "DELETE" }),
    onSuccess: refresh,
  });
  const moderate = useMutation({
    mutationFn: (body: { pinned?: boolean; locked?: boolean; removed?: boolean }) => api(`/forum-topics/${topicId}`, { method: "PATCH", body }),
    onSuccess: (_data, body) => {
      refresh();
      if (body.removed) onBack();
    },
  });

  return (
    <div className="space-y-4">
      <button type="button" onClick={onBack} className="text-sm text-brand-700">
        ← {t("back")}
      </button>
      <Query query={topic}>
        {(data) => {
          const roots = data.posts.filter((p) => !p.parent_post_id);
          const children = (id: string) => data.posts.filter((p) => p.parent_post_id === id);
          const canPost = !data.locked || data.can_moderate;
          const own = me.data?.id === data.author_user_id;
          const renderPost = (p: Post, depth: number) => (
            <li key={p.id} className={depth ? "ms-6 border-s-2 border-slate-100 ps-4" : undefined}>
              <article className="py-3">
                <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
                  <span className="font-medium text-slate-700">{fmt.name(p.author_name_en, p.author_name_ar)}</span>
                  {p.by_instructor && <Badge tone="green">{t("instructor")}</Badge>}
                  <span>{fmt.dateTime(p.created_at)}</span>
                  {p.edited_at && <span>({t("edited")})</span>}
                </div>
                {p.removed ? (
                  <p className="mt-1 text-sm italic text-slate-400">{t("removedPost")}</p>
                ) : (
                  <p className="mt-1 whitespace-pre-wrap text-sm text-slate-800">{p.body}</p>
                )}
                {!p.removed && (
                  <div className="mt-1 flex flex-wrap gap-1">
                    {canPost && (
                      <Button variant="ghost" className="px-2 py-1 text-xs" onClick={() => { setReplyTo(p.id); setReplyToText(""); }}>
                        {t("reply")}
                      </Button>
                    )}
                    {(p.author_user_id === me.data?.id || data.can_moderate) && (
                      <Button
                        variant="ghost"
                        className="px-2 py-1 text-xs text-red-700"
                        busy={remove.isPending && remove.variables === p.id}
                        onClick={() => { if (window.confirm(t("confirmDelete"))) remove.mutate(p.id); }}
                      >
                        {p.author_user_id === me.data?.id ? t("delete") : t("remove")}
                      </Button>
                    )}
                  </div>
                )}
                {replyTo === p.id && (
                  <form
                    className="mt-2 space-y-2"
                    onSubmit={(e) => {
                      e.preventDefault();
                      if (replyToText.trim()) post.mutate({ body: replyToText.trim(), parent_post_id: p.id });
                    }}
                  >
                    <Field label={t("replyTo", { name: fmt.name(p.author_name_en, p.author_name_ar) })}>
                      <Textarea rows={3} value={replyToText} maxLength={20000} onChange={(e) => setReplyToText(e.target.value)} />
                    </Field>
                    <div className="flex gap-2">
                      <Button type="submit" className="px-2 py-1 text-xs" busy={post.isPending} disabled={!replyToText.trim()}>
                        {t("sendReply")}
                      </Button>
                      <Button type="button" variant="secondary" className="px-2 py-1 text-xs" onClick={() => setReplyTo(null)}>
                        {t("cancel")}
                      </Button>
                    </div>
                  </form>
                )}
              </article>
              {children(p.id).length > 0 && <ul>{children(p.id).map((c) => renderPost(c, depth + 1))}</ul>}
            </li>
          );
          return (
            <>
              <article className="rounded-lg border border-slate-200 bg-white p-4">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <h2 className="text-lg font-semibold text-slate-900">{data.title}</h2>
                    <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-500">
                      {data.pinned && <Badge tone="blue">{t("pinned")}</Badge>}
                      {data.locked && <Badge tone="amber">{t("locked")}</Badge>}
                      <span>{fmt.name(data.author_name_en, data.author_name_ar)}</span>
                      <span>{fmt.dateTime(data.created_at)}</span>
                    </div>
                  </div>
                  {(data.can_moderate || own) && (
                    <div className="flex flex-wrap gap-2">
                      {data.can_moderate && (
                        <>
                          <Button variant="secondary" className="px-2 py-1 text-xs" busy={moderate.isPending} onClick={() => moderate.mutate({ pinned: !data.pinned })}>
                            {data.pinned ? t("unpin") : t("pin")}
                          </Button>
                          <Button variant="secondary" className="px-2 py-1 text-xs" busy={moderate.isPending} onClick={() => moderate.mutate({ locked: !data.locked })}>
                            {data.locked ? t("unlock") : t("lock")}
                          </Button>
                        </>
                      )}
                      <Button
                        variant="danger"
                        className="px-2 py-1 text-xs"
                        busy={moderate.isPending}
                        onClick={() => { if (window.confirm(t("confirmRemoveTopic"))) moderate.mutate({ removed: true }); }}
                      >
                        {t("removeTopic")}
                      </Button>
                    </div>
                  )}
                </div>
                <p className="mt-3 whitespace-pre-wrap text-sm text-slate-800">{data.body}</p>
              </article>
              <ErrorBox error={moderate.error || remove.error || post.error} />
              <section className="rounded-lg border border-slate-200 bg-white px-4">
                <h3 className="pt-3 text-sm font-semibold text-slate-700">{t("replies", { n: data.posts.length })}</h3>
                {roots.length ? <ul className="divide-y divide-slate-100">{roots.map((p) => renderPost(p, 0))}</ul> : <p className="py-3 text-sm text-slate-500">{t("noReplies")}</p>}
              </section>
              {canPost ? (
                <form
                  className="space-y-2 rounded-lg border border-slate-200 bg-white p-4"
                  onSubmit={(e) => {
                    e.preventDefault();
                    if (reply.trim()) post.mutate({ body: reply.trim(), parent_post_id: null });
                  }}
                >
                  <Field label={t("yourReply")}>
                    <Textarea rows={4} value={reply} maxLength={20000} onChange={(e) => setReply(e.target.value)} />
                  </Field>
                  <Button type="submit" busy={post.isPending && !post.variables?.parent_post_id} disabled={!reply.trim()}>
                    {t("post")}
                  </Button>
                </form>
              ) : (
                <p className="text-sm text-slate-500">{t("lockedNote")}</p>
              )}
            </>
          );
        }}
      </Query>
    </div>
  );
}
