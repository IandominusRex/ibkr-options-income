import { Suspense } from "react";
import { UniversePage } from "@/features/universe/UniversePage";

// useSearchParams (?add= and ?list= from Weekly candidates) needs a Suspense boundary under the App Router.
export default function Page() {
  return (
    <Suspense>
      <UniversePage />
    </Suspense>
  );
}
