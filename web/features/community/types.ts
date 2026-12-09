import type { components } from "@/lib/api-types";

/** The Weekly candidates read contract, taken from the generated types (src/api/models/community.py). */
type Schemas = components["schemas"];

export type Candidates = Schemas["CandidatesResponse"];
export type CandidateRun = Schemas["CommunityRunOut"];
export type Candidate = Schemas["CommunityTickerOut"];
export type CandidateSource = Schemas["CommunitySourceOut"];
export type Verdict = Candidate["python"]["verdict"];
export type Group = NonNullable<Candidate["group"]>;
