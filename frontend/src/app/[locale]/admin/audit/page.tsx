"use client";

import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { Card, Input, PageHeader, Query, Table, Td } from "@/components/ui";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";
import type { Items } from "@/lib/types";

type Entry = { id: string; occurred_at: string; actor_kind: string; action: string; target_type: string | null; target_id: string | null; after: unknown; actor_email: string | null; request_id: string | null };

export default function AuditPage() {
  const t = useTranslations("admin.audit");
  const fmt = useFmt();
  const [action, setAction] = useState("");
  const list = useQuery({ queryKey: ["audit", action], queryFn: () => api<Items<Entry>>("/audit-log", { query: { action, limit: 200 } }) });
  return (
    <div>
      <PageHeader title={t("title")} subtitle={t("subtitle")} />
      <Card>
        <Input className="mb-4 max-w-md" placeholder={t("filter")} value={action} onChange={(e) => setAction(e.target.value)} dir="ltr" />
        <Query query={list}>
          {(data) => (
            <Table head={[t("when"), t("actor"), t("action"), t("target"), t("details")]} empty={!data.items.length}>
              {data.items.map((e) => (
                <tr key={e.id}>
                  <Td className="whitespace-nowrap">{fmt.dateTime(e.occurred_at)}</Td>
                  <Td><span dir="ltr">{e.actor_email ?? e.actor_kind}</span></Td>
                  <Td><code dir="ltr">{e.action}</code></Td>
                  <Td className="text-xs">{e.target_type}</Td>
                  <Td><code className="line-clamp-2 break-all text-xs" dir="ltr">{e.after ? JSON.stringify(e.after) : ""}</code></Td>
                </tr>
              ))}
            </Table>
          )}
        </Query>
      </Card>
    </div>
  );
}
