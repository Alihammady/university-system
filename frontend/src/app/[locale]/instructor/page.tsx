"use client";

import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { Meetings } from "@/components/academic";
import { Card, PageHeader, Query } from "@/components/ui";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import { useFmt } from "@/lib/format";
import { useMe } from "@/lib/session";
import type { Items, Section } from "@/lib/types";

export default function InstructorHome() {
  const t = useTranslations("instructor.home");
  const fmt = useFmt();
  const me = useMe();
  const sections = useQuery({ queryKey: ["teaching"], queryFn: () => api<Items<Section>>("/me/teaching") });
  return (
    <div>
      <PageHeader title={t("title", { name: fmt.name(me.data?.full_name_en, me.data?.full_name_ar) })} subtitle={t("subtitle")} />
      <Query query={sections}>
        {(data) =>
          data.items.length ? (
            <div className="grid gap-4 md:grid-cols-2">
              {data.items.map((s) => (
                <Card key={s.id} title={<span dir="ltr">{s.course_code}-{s.section_code}</span>}>
                  <p className="font-medium">{fmt.name(s.title_en, s.title_ar)}</p>
                  <p className="mt-1 text-sm text-slate-600">{t("enrolled", { n: s.enrolled_count, capacity: s.capacity })} · {s.semester_code}</p>
                  <div className="mt-2 text-sm text-slate-600"><Meetings meetings={s.meetings} /></div>
                  <Link href={`/instructor/sections/${s.id}`} className="mt-3 inline-block rounded-md bg-brand-600 px-3 py-2 text-sm font-medium text-white hover:bg-brand-700">
                    {t("open")}
                  </Link>
                </Card>
              ))}
            </div>
          ) : (
            <Card><p className="text-sm text-slate-500">{t("none")}</p></Card>
          )
        }
      </Query>
    </div>
  );
}
