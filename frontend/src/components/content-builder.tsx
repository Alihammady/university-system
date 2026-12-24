"use client";

// Instructor content builder (ADR-025): modules of ordered items in one course offering.

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { Badge, Button, Card, ErrorBox, Field, Input, Modal, Notice, Query, Select, Textarea } from "@/components/ui";
import { fromLocalInput, moved, toLocalInput } from "@/components/teach/util";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";
import type { Items } from "@/lib/types";

export const ITEM_KINDS = ["page", "link", "video", "material", "assessment"] as const;
export type ItemKind = (typeof ITEM_KINDS)[number];

export type ModuleItem = {
  id: string;
  module_id: string;
  kind: ItemKind;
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
};

export type CourseModule = {
  id: string;
  title: string;
  description: string | null;
  position: number;
  status: "draft" | "published";
  unlock_at: string | null;
  published_at: string | null;
  items: ModuleItem[];
};

type ModulesResponse = { is_instructor: boolean; modules: CourseModule[] };
type Material = { id: string; title: string; kind: string };
type AssessmentOption = { id: string; title: string; type: string; status: string };

type ModuleForm = { id?: string; title: string; description: string; unlock: string; hadUnlock: boolean; publish: boolean };
type ItemForm = {
  id?: string;
  moduleId: string;
  kind: ItemKind;
  title: string;
  body: string;
  url: string;
  material_id: string;
  assessment_id: string;
  required: boolean;
  minutes: string;
};

export function ContentBuilder({ sectionId }: { sectionId: string }) {
  const t = useTranslations("teach.content");
  const fmt = useFmt();
  const client = useQueryClient();
  const key = ["modules", sectionId];
  const modules = useQuery({ queryKey: key, queryFn: () => api<ModulesResponse>(`/sections/${sectionId}/modules`) });
  const materials = useQuery({ queryKey: ["materials", sectionId], queryFn: () => api<Items<Material>>(`/sections/${sectionId}/materials`) });
  const assessments = useQuery({
    queryKey: ["section-assessments", sectionId],
    queryFn: () => api<Items<AssessmentOption>>(`/sections/${sectionId}/assessments`),
  });
  const [moduleForm, setModuleForm] = useState<ModuleForm | null>(null);
  const [itemForm, setItemForm] = useState<ItemForm | null>(null);
  const [deleting, setDeleting] = useState<{ kind: "module" | "item"; id: string; title: string } | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const refresh = () => client.invalidateQueries({ queryKey: key });

  const saveModule = useMutation({
    mutationFn: (f: ModuleForm) => {
      const unlock_at = fromLocalInput(f.unlock);
      if (f.id) {
        return api(`/modules/${f.id}`, {
          method: "PATCH",
          body: { title: f.title.trim(), description: f.description, unlock_at, clear_unlock: !unlock_at && f.hadUnlock },
        });
      }
      return api(`/sections/${sectionId}/modules`, {
        method: "POST",
        body: { title: f.title.trim(), description: f.description || null, unlock_at, publish: f.publish },
      });
    },
    onSuccess: (_, f) => { setModuleForm(null); setNotice(f.id ? t("moduleSaved") : t("moduleCreated")); refresh(); },
  });
  const setStatus = useMutation({
    mutationFn: (m: CourseModule) => api(`/modules/${m.id}`, { method: "PATCH", body: { status: m.status === "published" ? "draft" : "published" } }),
    onSuccess: (_, m) => { setNotice(m.status === "published" ? t("unpublished") : t("publishedNotice")); refresh(); },
  });
  const orderModules = useMutation({
    mutationFn: (ids: string[]) => api(`/sections/${sectionId}/modules/order`, { method: "POST", body: { ids } }),
    onSuccess: refresh,
  });
  const orderItems = useMutation({
    mutationFn: ({ moduleId, ids }: { moduleId: string; ids: string[] }) => api(`/modules/${moduleId}/items/order`, { method: "POST", body: { ids } }),
    onSuccess: refresh,
  });
  const saveItem = useMutation({
    mutationFn: (f: ItemForm) => {
      const body = {
        kind: f.kind,
        title: f.title.trim(),
        body: f.kind === "page" ? f.body : null,
        url: f.kind === "link" || f.kind === "video" ? f.url.trim() : null,
        material_id: f.kind === "material" ? f.material_id : null,
        assessment_id: f.kind === "assessment" ? f.assessment_id : null,
        required: f.required,
        estimated_minutes: f.minutes ? Number(f.minutes) : null,
      };
      return f.id
        ? api(`/module-items/${f.id}`, { method: "PUT", body })
        : api(`/modules/${f.moduleId}/items`, { method: "POST", body });
    },
    onSuccess: (_, f) => { setItemForm(null); setNotice(f.id ? t("itemSaved") : t("itemAdded")); refresh(); },
  });
  const remove = useMutation({
    mutationFn: (d: { kind: "module" | "item"; id: string }) => api(d.kind === "module" ? `/modules/${d.id}` : `/module-items/${d.id}`, { method: "DELETE" }),
    onSuccess: () => { setDeleting(null); setNotice(t("deleted")); refresh(); },
  });

  const newItem = (moduleId: string): ItemForm => ({
    moduleId, kind: "page", title: "", body: "", url: "", material_id: "", assessment_id: "", required: true, minutes: "",
  });
  const editItem = (i: ModuleItem): ItemForm => ({
    id: i.id, moduleId: i.module_id, kind: i.kind, title: i.title, body: i.body ?? "", url: i.url ?? "",
    material_id: i.material_id ?? "", assessment_id: i.assessment_id ?? "", required: i.required,
    minutes: i.estimated_minutes ? String(i.estimated_minutes) : "",
  });
  const itemReady = (f: ItemForm) =>
    !!f.title.trim() &&
    (f.kind === "page" ? !!f.body.trim()
      : f.kind === "link" || f.kind === "video" ? /^https?:\/\/\S+$/i.test(f.url.trim())
      : f.kind === "material" ? !!f.material_id
      : !!f.assessment_id) &&
    (!f.minutes || (Number(f.minutes) >= 1 && Number(f.minutes) <= 600));
  const busyOrder = orderModules.isPending || orderItems.isPending;

  return (
    <div className="space-y-4">
      <Card
        title={t("title")}
        actions={<Button onClick={() => setModuleForm({ title: "", description: "", unlock: "", hadUnlock: false, publish: false })}>{t("newModule")}</Button>}
      >
        <p className="text-sm text-slate-600">{t("intro")}</p>
      </Card>
      {notice && <Notice>{notice}</Notice>}
      <ErrorBox error={setStatus.error || orderModules.error || orderItems.error || remove.error} />
      <Query query={modules}>
        {(data) =>
          data.modules.length ? (
            <ol className="space-y-4">
              {data.modules.map((m, index) => {
                const minutes = m.items.reduce((sum, i) => sum + (i.estimated_minutes ?? 0), 0);
                return (
                  <li key={m.id}>
                    <Card
                      title={
                        <span className="flex flex-wrap items-center gap-2">
                          <span>{t("moduleN", { n: index + 1 })} · {m.title}</span>
                          <Badge tone={m.status === "published" ? "green" : "gray"}>{t(`status.${m.status}`)}</Badge>
                          {m.unlock_at && <Badge tone={new Date(m.unlock_at) > new Date() ? "amber" : "blue"}>{t("unlocks", { date: fmt.dateTime(m.unlock_at) })}</Badge>}
                        </span>
                      }
                      actions={
                        <div className="flex flex-wrap gap-1">
                          <Button variant="ghost" disabled={index === 0 || busyOrder} onClick={() => orderModules.mutate(moved(data.modules, index, -1))}>{t("moveUp")}</Button>
                          <Button variant="ghost" disabled={index === data.modules.length - 1 || busyOrder} onClick={() => orderModules.mutate(moved(data.modules, index, 1))}>{t("moveDown")}</Button>
                          <Button variant="secondary" busy={setStatus.isPending && setStatus.variables?.id === m.id} onClick={() => setStatus.mutate(m)}>
                            {m.status === "published" ? t("unpublish") : t("publish")}
                          </Button>
                          <Button
                            variant="secondary"
                            onClick={() => setModuleForm({ id: m.id, title: m.title, description: m.description ?? "", unlock: toLocalInput(m.unlock_at), hadUnlock: !!m.unlock_at, publish: m.status === "published" })}
                          >
                            {t("edit")}
                          </Button>
                          <Button variant="danger" onClick={() => setDeleting({ kind: "module", id: m.id, title: m.title })}>{t("delete")}</Button>
                        </div>
                      }
                    >
                      {m.description && <p className="mb-3 whitespace-pre-line text-sm text-slate-600">{m.description}</p>}
                      <p className="mb-2 text-xs text-slate-500">
                        {t("itemCount", { n: m.items.length })}{minutes ? ` · ${t("minutesTotal", { n: minutes })}` : ""}
                      </p>
                      {m.items.length ? (
                        <ul className="divide-y divide-slate-100 rounded-md border border-slate-100">
                          {m.items.map((item, i) => (
                            <li key={item.id} className="flex flex-wrap items-start justify-between gap-2 px-3 py-2 text-sm">
                              <div className="min-w-0">
                                <div className="flex flex-wrap items-center gap-2">
                                  <Badge tone="blue">{t(`kinds.${item.kind}`)}</Badge>
                                  <span className="font-medium">{item.title}</span>
                                  <Badge tone={item.required ? "amber" : "gray"}>{item.required ? t("required") : t("optional")}</Badge>
                                  {item.estimated_minutes && <span className="text-xs text-slate-500">{t("minutes", { n: item.estimated_minutes })}</span>}
                                </div>
                                <ItemDetail item={item} />
                              </div>
                              <div className="flex flex-wrap gap-1">
                                <Button variant="ghost" disabled={i === 0 || busyOrder} onClick={() => orderItems.mutate({ moduleId: m.id, ids: moved(m.items, i, -1) })}>{t("moveUp")}</Button>
                                <Button variant="ghost" disabled={i === m.items.length - 1 || busyOrder} onClick={() => orderItems.mutate({ moduleId: m.id, ids: moved(m.items, i, 1) })}>{t("moveDown")}</Button>
                                <Button variant="secondary" onClick={() => setItemForm(editItem(item))}>{t("edit")}</Button>
                                <Button variant="ghost" onClick={() => setDeleting({ kind: "item", id: item.id, title: item.title })}>{t("delete")}</Button>
                              </div>
                            </li>
                          ))}
                        </ul>
                      ) : (
                        <p className="text-sm text-slate-500">{t("noItems")}</p>
                      )}
                      <div className="mt-3">
                        <Button variant="secondary" onClick={() => setItemForm(newItem(m.id))}>{t("addItem")}</Button>
                      </div>
                    </Card>
                  </li>
                );
              })}
            </ol>
          ) : (
            <Card><p className="text-sm text-slate-500">{t("noModules")}</p></Card>
          )
        }
      </Query>

      <Modal title={moduleForm?.id ? t("editModule") : t("newModule")} open={!!moduleForm} onClose={() => setModuleForm(null)}>
        {moduleForm && (
          <div className="space-y-3">
            <Field label={t("moduleTitle")}><Input value={moduleForm.title} maxLength={200} onChange={(e) => setModuleForm({ ...moduleForm, title: e.target.value })} /></Field>
            <Field label={t("description")}><Textarea rows={3} maxLength={4000} value={moduleForm.description} onChange={(e) => setModuleForm({ ...moduleForm, description: e.target.value })} /></Field>
            <Field label={t("unlockAt")} hint={t("unlockHint")}>
              <Input type="datetime-local" value={moduleForm.unlock} onChange={(e) => setModuleForm({ ...moduleForm, unlock: e.target.value })} />
            </Field>
            {!moduleForm.id && (
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={moduleForm.publish} onChange={(e) => setModuleForm({ ...moduleForm, publish: e.target.checked })} />
                {t("publishNow")}
              </label>
            )}
            <ErrorBox error={saveModule.error} />
            <Button busy={saveModule.isPending} disabled={!moduleForm.title.trim()} onClick={() => saveModule.mutate(moduleForm)}>{t("save")}</Button>
          </div>
        )}
      </Modal>

      <Modal title={itemForm?.id ? t("editItem") : t("addItem")} open={!!itemForm} onClose={() => setItemForm(null)}>
        {itemForm && (
          <div className="space-y-3">
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label={t("kind")}>
                <Select value={itemForm.kind} onChange={(e) => setItemForm({ ...itemForm, kind: e.target.value as ItemKind })}>
                  {ITEM_KINDS.map((k) => <option key={k} value={k}>{t(`kinds.${k}`)}</option>)}
                </Select>
              </Field>
              <Field label={t("itemTitle")}><Input value={itemForm.title} maxLength={200} onChange={(e) => setItemForm({ ...itemForm, title: e.target.value })} /></Field>
            </div>
            {itemForm.kind === "page" && (
              <Field label={t("body")} hint={t("bodyHint")}>
                <Textarea rows={8} maxLength={50000} value={itemForm.body} onChange={(e) => setItemForm({ ...itemForm, body: e.target.value })} />
              </Field>
            )}
            {(itemForm.kind === "link" || itemForm.kind === "video") && (
              <Field label={itemForm.kind === "video" ? t("videoUrl") : t("url")} hint={t("urlHint")}>
                <Input type="url" dir="ltr" value={itemForm.url} placeholder="https://" onChange={(e) => setItemForm({ ...itemForm, url: e.target.value })} />
              </Field>
            )}
            {itemForm.kind === "material" && (
              <Field label={t("material")} hint={t("materialHint")}>
                <Select value={itemForm.material_id} onChange={(e) => setItemForm({ ...itemForm, material_id: e.target.value })}>
                  <option value="">{t("choose")}</option>
                  {materials.data?.items.map((m) => <option key={m.id} value={m.id}>{m.title}</option>)}
                </Select>
              </Field>
            )}
            {itemForm.kind === "assessment" && (
              <Field label={t("assessment")}>
                <Select value={itemForm.assessment_id} onChange={(e) => setItemForm({ ...itemForm, assessment_id: e.target.value })}>
                  <option value="">{t("choose")}</option>
                  {assessments.data?.items.map((a) => (
                    <option key={a.id} value={a.id}>{a.title} ({t(`assessmentTypes.${a.type === "quiz" ? "quiz" : "assignment"}`)}{a.status !== "published" ? ` · ${t("status.draft")}` : ""})</option>
                  ))}
                </Select>
              </Field>
            )}
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label={t("estimated")}>
                <Input type="number" min={1} max={600} value={itemForm.minutes} onChange={(e) => setItemForm({ ...itemForm, minutes: e.target.value })} />
              </Field>
              <label className="flex items-center gap-2 self-end pb-2 text-sm">
                <input type="checkbox" checked={itemForm.required} onChange={(e) => setItemForm({ ...itemForm, required: e.target.checked })} />
                {t("requiredLabel")}
              </label>
            </div>
            {itemForm.kind === "assessment" && <p className="text-xs text-slate-500">{t("assessmentHint")}</p>}
            <ErrorBox error={saveItem.error} />
            <Button busy={saveItem.isPending} disabled={!itemReady(itemForm)} onClick={() => saveItem.mutate(itemForm)}>{t("save")}</Button>
          </div>
        )}
      </Modal>

      <Modal title={t("confirmDelete")} open={!!deleting} onClose={() => setDeleting(null)}>
        {deleting && (
          <div className="space-y-3">
            <p className="text-sm">{deleting.kind === "module" ? t("deleteModuleText", { title: deleting.title }) : t("deleteItemText", { title: deleting.title })}</p>
            <ErrorBox error={remove.error} />
            <div className="flex gap-2">
              <Button variant="danger" busy={remove.isPending} onClick={() => remove.mutate(deleting)}>{t("delete")}</Button>
              <Button variant="secondary" onClick={() => setDeleting(null)}>{t("cancel")}</Button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}

function ItemDetail({ item }: { item: ModuleItem }) {
  const t = useTranslations("teach.content");
  const fmt = useFmt();
  if (item.kind === "page" && item.body) return <p className="mt-1 line-clamp-2 whitespace-pre-line text-xs text-slate-600">{item.body}</p>;
  if ((item.kind === "link" || item.kind === "video") && item.url)
    return <a href={item.url} target="_blank" rel="noopener noreferrer" dir="ltr" className="mt-1 block truncate text-xs text-brand-700 underline">{item.url}</a>;
  if (item.kind === "material") return <p className="mt-1 text-xs text-slate-600">{item.material_title ?? "—"}</p>;
  if (item.kind === "assessment")
    return (
      <p className="mt-1 text-xs text-slate-600">
        {t("due", { date: fmt.dateTime(item.assessment_due_at) })}
        {item.assessment_status && item.assessment_status !== "published" && <> · {t("status.draft")}</>}
      </p>
    );
  return null;
}
