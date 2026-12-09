import { Suspense } from "react";
import { CandidatesPage } from "@/features/community/CandidatesPage";

// useSearchParams (the open group) needs a Suspense boundary under the App Router.
export default function Page() {
  return (
    <Suspense>
      <CandidatesPage />
    </Suspense>
  );
}
