import type { components } from "@/lib/api-types";

// Aliased from the generated OpenAPI schema (web/lib/api-types.ts, regenerated from
// docs/web/openapi.json) rather than hand-duplicated: src/api/models/claude_context.py is the
// source of truth. Python's list fields with a default come out optional in that file, so the
// page reads them through `?? []`.
type S = components["schemas"];

export type ClaudeContext = S["ClaudeContextResponse"];
export type MarketPicture = S["MarketPicture"];
export type RegimeState = S["RegimeState"];
export type IndexRegime = S["IndexRegime"];
export type MarketRegime = S["MarketRegime"];
export type RegimeLimit = S["RegimeLimitOut"];
export type LeveragedLimit = S["LeveragedLimitOut"];
export type CallContext = S["CallContextOut"];
export type Dropped = S["DroppedOut"];
export type Dossier = S["DossierOut"];
export type DossierEvent = S["DossierEvent"];
export type DossierReported = S["DossierReported"];
export type DossierFact = S["DossierFact"];
export type PictureStory = S["PictureStory"];
export type PictureFact = S["PictureFact"];

// Mastermind B1 (plan Task 27/28): what Claude sees, its record, its rungs and its audit.
export type Knowledge = S["KnowledgeResponse"];
export type KnowledgeSnapshot = S["KnowledgeSnapshotOut"];
export type KnowledgeBlock = S["KnowledgeBlockOut"];
export type KnowledgeFact = S["KnowledgeFactOut"];
export type Episodes = S["EpisodesResponse"];
export type EpisodeCounts = S["EpisodeCountsOut"];
export type Rung = S["RungOut"];
export type Audits = S["AuditsResponse"];
export type WeekVerdict = S["WeekVerdictOut"];

// Mastermind B2 (plan Task 17/18): today's plan, read-only here.
export type Plan = S["PlanResponse"];
export type PlanItem = S["PlanItemOut"];
export type PlanCheck = S["PlanCheckOut"];
export type PlanDay = S["PlanDayOut"];
export type PlanAvailability = S["PlanAvailabilityOut"];
