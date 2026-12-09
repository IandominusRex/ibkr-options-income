import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "@/lib/api";
import type { Candidates } from "./types";

/** `GET /community/candidates`, one key for the page and Research's summary card. */
export function useCandidates() {
  return useQuery({
    queryKey: ["community", "candidates"],
    queryFn: () => apiFetch<Candidates>("/community/candidates"),
    placeholderData: (prev) => prev,
    refetchInterval: 5 * 60_000,
  });
}
