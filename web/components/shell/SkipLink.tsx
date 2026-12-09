/**
 * The first stop for a keyboard: jumps past the rail to the page's content (`<main id="main">` in the root
 * layout). Visually hidden until focused, then a pill at the top-left above everything.
 */
export function SkipLink() {
  return (
    <a
      href="#main"
      className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:inline-flex focus:min-h-11 focus:items-center focus:rounded-full focus:border focus:border-control focus:bg-surface focus:px-[18px] focus:text-sm focus:font-bold focus:text-content"
    >
      Skip to content
    </a>
  );
}
