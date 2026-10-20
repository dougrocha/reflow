import Link from "next/link";
import { FileQuestion } from "lucide-react";
import { SiteHeader } from "@/components/app/site-header";
import { SiteFooter } from "@/components/app/site-footer";
import { EmptyState } from "@/components/app/empty-state";
import { CONTAINER } from "@/components/app/layout";
import { buttonVariants } from "@/components/ui/button-variants";
import { cn } from "@/lib/utils";

export default function NotFound() {
  return (
    <div className="flex min-h-dvh flex-col">
      <SiteHeader />
      <main id="main" tabIndex={-1} className="flex-1 focus:outline-none">
        <div className={cn(CONTAINER, "py-16")}>
          <EmptyState
            icon={FileQuestion}
            headingLevel={1}
            title="Page not found"
            description="There is no page at this address. The document may have been renamed, or it is not in this library."
            action={<Link href="/" className={buttonVariants()}>Go to documents</Link>}
          />
        </div>
      </main>
      <SiteFooter />
    </div>
  );
}
