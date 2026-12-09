import clsx from "clsx";
import type { ReactNode } from "react";

/**
 * A page's head (web/DESIGN.md, Components): the back slot first (`PageTrail`, or nothing on a top-level
 * page), the 24px/800 title as the page's one h1, one muted line under it, and the page's actions on the
 * right of the title (Refresh, a link to a sibling page). A plain div, not a header element: the console's banner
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
      {/* One wrapping row. The DOM order is title, dek, actions; the visual order is title, actions, dek, so the
          dek takes a whole line under both and the actions sit beside the title at every width. Without that a
          long dek filled the title's cell and a phone dropped a lone Refresh icon onto a row of its own. */}
      <div className={clsx("flex flex-wrap items-center justify-between gap-x-3 gap-y-1", back && "mt-1")}>
        <h1 className="order-1 min-w-0 text-2xl font-extrabold tracking-[-0.015em]">{title}</h1>
        {dek && (
          <div className="order-3 basis-full">
            <p className="max-w-[65ch] text-sm text-muted">{dek}</p>
          </div>
        )}
        {actions && <div className="order-2 flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
    </div>
  );
}
