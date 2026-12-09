import clsx from "clsx";
import type { ReactNode } from "react";

/**
 * A page's head (web/DESIGN.md, Components): the back slot first (`PageTrail`, or nothing on a top-level
 * page), the 24px/800 title as the page's one h1, one muted line under it, and the page's actions on the
 * right (Refresh, a link to a sibling page). A plain div, not a header element: the console's banner
 * landmark is not repeated on every page. Home keeps its hero and does not use it.
 */
export function PageHeader({
  back,
  title,
  dek,
  actions,
  className,
}: {
  back?: ReactNode;
  title: ReactNode;
  dek?: ReactNode;
  actions?: ReactNode;
  className?: string;
}) {
  return (
    <div className={className}>
      {back}
      <div className={clsx("flex flex-wrap justify-between gap-3", back && "mt-1", dek ? "items-start" : "items-center")}>
        <div className="min-w-0">
          <h1 className="text-2xl font-extrabold tracking-[-0.015em]">{title}</h1>
          {dek && <p className="mt-1 max-w-[65ch] text-sm text-muted">{dek}</p>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
    </div>
  );
}
