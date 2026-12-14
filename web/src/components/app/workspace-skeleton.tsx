import { Skeleton } from "@/components/ui/skeleton";

// What each workspace screen looks like while it loads, bar for bar, so nothing moves when it
// arrives: the viewer is one 48 px bar from xl up and two rows below; the inspector is the header,
// its toolbar and the dock's tabs; the compare screen is the header, its toolbar and the columns.

const LOADING = { view: "Loading document…", inspect: "Loading the inspector…", compare: "Loading the comparison…" };

/** The header's start: the back link and the title. */
function Lead() {
  return (
    <>
      <Skeleton className="size-8 shrink-0" />
      <Skeleton className="h-4 w-56 max-w-[50%]" />
    </>
  );
}

export function WorkspaceSkeleton({ variant }: { variant: "view" | "inspect" | "compare" }) {
  return (
    <div aria-busy="true" className="flex min-h-0 flex-1 flex-col">
      <span className="sr-only">{LOADING[variant]}</span>
      {variant === "view" ? <ViewerBars /> : (
        <>
          <div className="flex h-12 shrink-0 items-center gap-2 border-b px-2 sm:px-3">
            <Lead />
            <Skeleton className="ml-auto h-8 w-32 max-md:w-8" />
          </div>
          <div className="flex h-11 shrink-0 items-center gap-2 border-b px-2 sm:px-3">
            <Skeleton className="h-8 w-40 max-sm:w-28" />
            <Skeleton className="h-8 w-32" />
            {variant === "inspect" ? <Skeleton className="ml-auto h-8 w-24" /> : null}
          </div>
        </>
      )}
      {variant === "view" ? (
        <div className="flex min-h-0 flex-1 bg-muted/40">
          <div className="hidden w-72 flex-col gap-3 border-r bg-card p-5 lg:flex">
            <Skeleton className="mb-2 h-8 w-full" />
            {Array.from({ length: 8 }, (_, i) => <Skeleton key={i} className="h-4 w-full" />)}
          </div>
          <div className="flex flex-1 justify-center p-4"><Skeleton className="h-full w-full max-w-3xl rounded-xl" /></div>
        </div>
      ) : variant === "inspect" ? (
        <div className="flex min-h-0 flex-1 flex-col">
          <div className="h-10 shrink-0 border-b bg-muted/40 max-md:h-13" />
          <div className="flex min-h-0 flex-1">
            <div className="flex flex-[62] items-start justify-center bg-muted/40 p-4"><Skeleton className="aspect-[17/22] w-full max-w-2xl" /></div>
            <div className="hidden flex-[38] flex-col gap-3 border-l p-4 md:flex">
              <Skeleton className="h-6 w-1/2" />
              {Array.from({ length: 6 }, (_, i) => <Skeleton key={i} className="h-4 w-full" />)}
            </div>
          </div>
        </div>
      ) : (
        <div className="grid min-h-0 flex-1 grid-cols-[repeat(3,minmax(18rem,1fr))] overflow-hidden">
          {Array.from({ length: 3 }, (_, i) => (
            <div key={i} className="flex flex-col gap-3 border-r p-3">
              <Skeleton className="h-6 w-1/2" />
              {Array.from({ length: 6 }, (_, j) => <Skeleton key={j} className="h-4 w-full" />)}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

// The viewer's bars: from xl up, the header and the toolbar share one row; below, the toolbar is a
// row of its own under the header.
function ViewerBars() {
  return (
    <div className="flex shrink-0 flex-wrap border-b">
      <div className="flex h-12 min-w-0 flex-1 items-center gap-2 px-2 sm:px-3 xl:max-w-[min(26rem,28%)]">
        <Lead />
      </div>
      <div className="order-3 flex h-11 basis-full items-center gap-2 border-t px-2 sm:px-3 xl:order-2 xl:h-12 xl:basis-0 xl:flex-1 xl:border-t-0">
        <Skeleton className="h-8 w-56 max-sm:w-20" />
        <Skeleton className="h-8 w-24" />
        <Skeleton className="h-8 w-40 max-sm:w-8" />
      </div>
      <div className="order-2 flex h-12 items-center gap-2 px-2 sm:px-3 xl:order-3">
        <Skeleton className="h-8 w-32 max-md:w-8" />
      </div>
    </div>
  );
}
