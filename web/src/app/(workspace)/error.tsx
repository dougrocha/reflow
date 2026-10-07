"use client";

import { ErrorState } from "@/components/app/error-state";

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
