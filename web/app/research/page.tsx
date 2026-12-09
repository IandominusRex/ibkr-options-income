import { Suspense } from "react";
import { ResearchPage } from "@/features/research/ResearchPage";

// useSearchParams (the list) needs a Suspense boundary under the App Router.
export default function Page() {
  return (
    <Suspense>
      <ResearchPage />
    </Suspense>
  );
}
