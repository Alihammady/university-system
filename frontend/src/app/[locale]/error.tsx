"use client";

import { useEffect } from "react";

function isStaleBuild(error: Error) {
  return /ChunkLoadError|Loading chunk|Loading CSS chunk|Failed to fetch dynamically imported module/i.test(
    `${error.name} ${error.message}`,
  );
}

// Page-level errors keep the html shell; a stale build after a redeploy reloads once.
export default function PageError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  useEffect(() => {
    console.error(error);
    if (isStaleBuild(error) && !sessionStorage.getItem("reloaded-after-build")) {
      sessionStorage.setItem("reloaded-after-build", "1");
      window.location.reload();
    }
  }, [error]);
  return (
    <div className="mx-auto max-w-md p-10 text-center">
      <h1 className="mb-2 text-lg font-semibold">Something went wrong / حدث خطأ</h1>
      <p className="mb-4 text-sm text-slate-600">Reload the page. If it happens again, sign in again.</p>
      <button className="rounded-md bg-brand-600 px-3 py-2 text-sm text-white" onClick={() => (isStaleBuild(error) ? window.location.reload() : reset())}>
        Reload / إعادة التحميل
      </button>
    </div>
  );
}
