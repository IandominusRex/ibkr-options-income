# The Mastermind's refinement protocol (week review R-18, D5)

Written 2026-12-23 for the week review's Task 24 (plan `docs/superpowers/plans/2026-12-22-week-review-fixes.md`, ruling R-18,
decision D5; spec `docs/superpowers/specs/2026-12-22-week-review-after-audit-design.md`). This is a working protocol, not a
pre-registration: it changes nothing a pre-registration fixes, and where it touches one it says so. A person reads and applies it.
Nothing here is an input to a gate, a weight or a size.

## 1. Purpose

The Mastermind is kept as record-only context (D5 (a)): its brief, its 08:45 check and its amendments are read by the reviewer and by
a person, and `plan_cap` ships at R0. It is improved in **scheduled steps**, so that each measurement window (B1's levers, B2's
`plan_cap`) measures one fixed version of the fact blocks, the prompts and the plan's validation. A fix made when it is noticed would
open a new window each time; a fix made on a schedule opens one window per release, and its date is in the log below.

## 2. The weekly review

Every Monday, for the ISO week that ended:

1. Run `python -m scripts.mastermind_issues --week <ISO week>` (for example `--week 2026-W52`). It reads the Mastermind's store
   `mode=ro` through `src/common/brief_view.py` and prints; it writes nothing and needs no IBKR connection.
2. Read the daily health line the EOD run posted each evening (brief and check status, a missing brief's cause, lateness, amendments
   and their cost, items, grounding removals) against the report.
3. Copy each **new** issue worth keeping into the issue queue in section 7, with its date, source, the evidence (the report's line, a
   run id, a plan day) and a proposed fix. An issue seen twice is one row with both dates. Do not fix anything on the day.
4. Close the week by marking each queued issue `queued`, `rejected` (with why) or, once released, `released <n>`.

## 3. Issue sources

| Source | Where it is read | What counts as an issue |
|---|---|---|
| The daily health line | the EOD message; `brief_view.health(day)` | a brief or check that did not end ok, a late brief, a day with grounding removals |
| Run failures and their causes | `mm_runs` through `week_runs`; the report's first section | any run `missing` or `running` with its cause (`usage_limit`, `facts_timeout`, `budget`, `late`, `error`, ...); a brief that finished at or after 07:00 ET |
| Items dropped and grounding removals | `mm_briefs.dropped` through `week_plans`; the report's second and third sections | a reason that recurs (`unknown_symbol`, `falsifier_not_own_name`, `bad_lots`, `ungrounded`, `invalid_ids`, ...), items kept without a falsifier |
| Falsifier flags and fired items | `mm_checks` through `week_flags`; the report's fourth section | a check that raised flags with no falsifier fired, a falsifier that cannot be measured, a source the check could not read (`premarket`, `news`) |
| Cost and latency | `mm_briefs.cost_usd` and `latency_ms` through `week_plans`; the report's fifth section | a day far above the week's others, a call near the governor's budget |
| The claim audit's findings | the blinded claim audit's report (B1 pre-registration); read by hand, it is not in the store | a claim marked unsupported or overstated |

## 4. The release rule

- **At most one release every 4 weeks.** A release is built **only from queued issues**: nothing outside the queue goes in.
- It is merged in the usual window (between the brief and the 08:45 check), as one change.
- A release that changes the fact blocks, a prompt file, the configured model or effort, or the plan's validation is a **new
  measurement window**: it records a new `context_version`, a new prompt hash and the date it opened. The log below holds, for each
  release, its date, the four G5 values (`context_version`, the reviewer's prompt hash, the roll prompt hash, the Mastermind prompt
  hash, printed by the command in section 6) and the issues it closes.
- **An early release.** A defect that makes a **shown fact false** may cut a release before 4 weeks have passed. It is still queued,
  still documented in the log, and still merged as one change; the date of the previous release does not move.
- **Never an edit mid-window.** Between releases, no file in `fact_context.CONTEXT_MODULES`, no prompt file and no model or effort
  setting changes, and the validation in `src/mastermind/plan.py` does not change. Work that does not change a window key (a
  launcher fix, a log line, a report) may be merged at any time and is noted in the log's queue as `no window`.

## 5. What a release may never change

A release does not move the pre-registrations' bars (`preregistration-mastermind-b1.md`, `preregistration-mastermind-b2.md`), a lever's
rung (a promotion or a demotion needs its own command and evidence), the envelope, a breaker, the universe, a risk limit or the
primary metric. Each of those needs its own ruling and, where a pre-registration is concerned, a new version file. A release changes
what the Mastermind is shown and how its answer is checked, not what any of it is allowed to do.

## 6. The log

Print the four values with:

```
python -c "from src.claude import fact_context as f; from src.mastermind import prompts as p; print(f.context_version(), f.prompt_hash('review'), f.prompt_hash('roll'), p.prompt_hash())"
```

| Release | Date | `context_version` / review / roll / Mastermind hashes | Issues closed |
|---|---|---|---|
| 1 (week review Section D) | 2026-12-23 | `cb8b9c9f87ad` / `92a4d5e555aa` / `9d76e1d011b1` / `4282ee2f001e` | MM-1 (regime record fresh after the last refresh), MM-2 (a spent amendment budget stops the polling), MM-3 (a hang leaves a trace and fails fast), MM-4 (a name item is falsified only by its own level; one index-shock amendment a day), MM-5 (episodes look back five sessions), the usage-limit recovery and the daily health line, W-11's prose (the reviewer's universe prose follows the purge) and the lane's F7 |

The hashes of release 1 are those after the plan's Task 23; the Mastermind prompt hash changed with MM-4 (`2026-12-b2.5`), the
context version with MM-1 and the reviewer's hash with Task 23. The baseline before Section D was
`111cb790b122 501728c4184c 9d76e1d011b1 b184f937c2f4`.

## 7. The issue queue

| Date | Source | Evidence | Proposed fix | Status |
|---|---|---|---|---|
| 2026-12-30 | the open-items review | `track_record._load_actions` leaves out only Claude's own kinds, so rows that withheld nothing (`envelope_record`, `tech_cap_record`, `stacking_record`, `vrp_lane_record`, `open_iv_flag`, `les_record`) can count in the sizing fact | Leave out every record-only kind | queued |
| 2026-12-30 | the open-items review | `src/common/value_text.py::_fair_value_line` tells the reviewer "effective, Claude's clamped"; since ruleset v5 nothing is clamped | Say "Claude's scenario" and its letter | queued |
| 2026-12-30 | the B1 review's M3 | The grounding check accepts any number anywhere in the prompt, looser than R-D3's "fact blocks and candidate lines" | The operator rules first: narrow it, or accept it | queued |
| 2026-12-30 | B2 Part 1, items 4 and 8 | The `=== PLAN ===` header and both roles say the plan's cap is not applied | Change them in the release that promotes `plan_cap`, never before | queued |
| 2026-12-30 | B2 Part 1, item 4 | A lot whose pause ends without an amendment still meets the plan's old cap; spec §9.1 says the deterministic size | Decide before `plan_cap` is promoted | queued |
