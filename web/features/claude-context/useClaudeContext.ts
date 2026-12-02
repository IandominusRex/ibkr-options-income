"use client";

import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "@/lib/api";
import type { Audits, ClaudeContext, Episodes, Knowledge, Plan, Rung } from "./types";

/**
 * The one request behind everything the market-picture build shows (What Claude knows, Home's
 * Market card, a name's notes, Trades, News). One query key, so a page that mounts several of
 * them asks once; a failed request leaves each consumer to say so itself.
 */
export function useClaudeContext() {
  return useQuery({
    queryKey: ["claude-context"],
    queryFn: () => apiFetch<ClaudeContext>("/claude/context"),
    refetchInterval: 60_000,
    staleTime: 30_000,
  });
}

// The four sections Mastermind B1 appended to the page (plan Task 28). Each reads its own
// read-only route, so one failing leaves the others, and the sections above, showing.

export function useKnowledge() {
  return useQuery({
    queryKey: ["claude-knowledge"],
    queryFn: () => apiFetch<Knowledge>("/claude/knowledge"),
    refetchInterval: 60_000,
    staleTime: 30_000,
  });
}

export function useEpisodes() {
  return useQuery({
    queryKey: ["claude-episodes"],
    queryFn: () => apiFetch<Episodes>("/claude/episodes"),
    refetchInterval: 300_000,
    staleTime: 120_000,
  });
}

export function useRungs() {
  return useQuery({
    queryKey: ["claude-rungs"],
    queryFn: () => apiFetch<Rung[]>("/claude/rungs"),
    refetchInterval: 300_000,
    staleTime: 120_000,
  });
}

export function useAudits() {
  return useQuery({
    queryKey: ["claude-audits"],
    queryFn: () => apiFetch<Audits>("/claude/audits"),
    refetchInterval: 300_000,
    staleTime: 120_000,
  });
}

// Mastermind B2 (plan Task 18): today's plan. Read-only; the brief runs once a day and the check at
// 08:45 ET, so a slow refetch is enough.
export function usePlan() {
  return useQuery({
    queryKey: ["claude-plan"],
    queryFn: () => apiFetch<Plan>("/claude/plan"),
    refetchInterval: 300_000,
    staleTime: 120_000,
  });
}
