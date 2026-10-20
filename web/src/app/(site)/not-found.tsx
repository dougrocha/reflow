import Link from "next/link";
import { FileQuestion } from "lucide-react";
import { EmptyState } from "@/components/app/empty-state";
import { CONTAINER } from "@/components/app/layout";
import { buttonVariants } from "@/components/ui/button-variants";
import { cn } from "@/lib/utils";

// notFound() inside the site group renders here, within the (site) layout that already has
// the header, <main> and footer. The root not-found.tsx carries its own chrome for URLs that
// match no route at all.
export default function SiteNotFound() {
  return (
    <div className={cn(CONTAINER, "py-16")}>
      <EmptyState
        icon={FileQuestion}
        headingLevel={1}
        title="Page not found"
        description="There is no page at this address. The document may have been renamed, or it is not in this library."
        action={<Link href="/" className={buttonVariants()}>Go to documents</Link>}
      />
    </div>
  );
}
