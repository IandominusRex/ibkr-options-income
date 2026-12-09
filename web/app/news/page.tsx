import type { Metadata } from "next";
import { Suspense } from "react";
import { NewsPage } from "@/features/news/NewsPage";

export const metadata: Metadata = { title: "News" };

// useSearchParams (the feed's group and symbol) needs a Suspense boundary under the App Router.
export default function Page() {
  return (
    <Suspense>
      <NewsPage />
    </Suspense>
  );
}
