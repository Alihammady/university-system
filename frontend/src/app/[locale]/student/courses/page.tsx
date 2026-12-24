"use client";

import { useTranslations } from "next-intl";
import { CourseCard, useMyCourses } from "@/components/content";
import { Card, PageHeader, Query } from "@/components/ui";

export default function MyCoursesPage() {
  const t = useTranslations("learn.courses");
  const courses = useMyCourses();
  return (
    <div>
      <PageHeader title={t("title")} subtitle={t("subtitle")} />
      <Query query={courses}>
        {(data) => {
          const mine = data.items.filter((c) => !c.teaching);
          return mine.length ? (
            <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
              {mine.map((c) => (
                <CourseCard key={c.section_id} course={c} />
              ))}
            </ul>
          ) : (
            <Card>
              <p className="text-sm text-slate-500">{t("empty")}</p>
            </Card>
          );
        }}
      </Query>
    </div>
  );
}
