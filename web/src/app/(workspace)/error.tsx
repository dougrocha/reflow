"use client";

import dynamic from "next/dynamic";

const ErrorState = dynamic(() => import("@/components/app/error-state").then((m) => m.ErrorState));

export default function WorkspaceError({ retry }: { error: Error & { digest?: string }; retry: () => void }) {
  return (
    <div className="grid flex-1 place-items-center p-6">
      <ErrorState
        title="This document could not be opened"
        description="Something went wrong while loading it. Try again, or go back to the document list."
        onRetry={retry}
        homeHref="/"
      />
    </div>
  );
}
