"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

// /#<slug> was the old dashboard anchor: send it to the document overview. #reflow=… belongs to
// ReflowLinks (the open viewer dialog) and is left alone.
export function HashRedirect({ slugs }: { slugs: string[] }) {
  const router = useRouter();
  useEffect(() => {
    const go = () => {
      const hash = decodeURIComponent(window.location.hash.slice(1));
      if (hash && !hash.startsWith("reflow=") && slugs.includes(hash)) router.replace(`/docs/${hash}`);
    };
    go();
    window.addEventListener("hashchange", go);
    return () => window.removeEventListener("hashchange", go);
  }, [router, slugs]);
  return null;
}
