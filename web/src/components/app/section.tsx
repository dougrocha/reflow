import { useId, type ReactNode } from "react";

export function Section({
  id, title, description, actions, children, srOnlyTitle = false,
}: {
  id?: string;
  title: string;
  description?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  srOnlyTitle?: boolean;
}) {
  const headingId = useId();
  return (
    <section id={id} aria-labelledby={headingId} className="flex flex-col gap-4 sm:gap-6">
      <div className={srOnlyTitle ? "sr-only" : "flex flex-col gap-1 sm:flex-row sm:items-end sm:justify-between sm:gap-4"}>
        <div className="flex flex-col gap-1">
          <h2 id={headingId} className="type-h2">{title}</h2>
          {description ? <p className="type-small text-muted-foreground">{description}</p> : null}
        </div>
        {actions ? <div className="flex flex-wrap gap-2">{actions}</div> : null}
      </div>
      {children}
    </section>
  );
}
