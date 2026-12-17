"use client";

import { useEffect } from "react";
import { Loading } from "@/components/ui";
import { useRouter } from "@/i18n/routing";
import { homeFor, useApiLocale, useMe } from "@/lib/session";

// Role redirect (architecture §4.1): send the user to their primary portal.
export default function Home() {
  useApiLocale();
  const me = useMe();
  const router = useRouter();
  useEffect(() => {
    if (me.isLoading) return;
    router.replace(homeFor(me.data?.primary_role));
  }, [me.isLoading, me.data, router]);
  return <Loading />;
}
