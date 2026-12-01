# Sprint 3 plan: team southern-glitter

Written Mon Nov 30, 2026 (Jason, drafted with Claude Code). Covers Sprint 3: Thu Nov 19 to **Wed Dec 2, 11:59pm ET**. Read this together with `AGENTS.md`, `docs/backlog.md`, `docs/decisions.md` and `docs/sprint-2-plan.md` (its contracts 5.1 to 5.6 still apply).

**For AI agents:** `AGENTS.md` still governs how you work (one issue at a time, branch per issue, tests, no secrets, never push to `main`, never merge). This file adds the Sprint 3 specifics: who owns what, in which order, and the **shared contracts in section 5**, which let three people build matching in parallel. Build only the issues your human owns. Do not change a contract on your own; if one looks wrong, stop and ask your human, who raises it in the group.

---

## 1. What Sprint 3 is graded on

From the assignment ("Project: Sprint 3 - MVP Development", 15 points) and the [requirements repo](https://github.com/yale-mgt-656-fall-2026/project-requirements):

- our **core features and AI feature work on staging**;
- we have **started our technical-challenge items**, listed in `docs/mgt656/technical.md`;
- `docs/mgt656/sprints/sprint-3.md` is on `main`;
- graded on what shipped, the report, and how we worked (backlog, reviewed pull requests with `Closes #N`, "what the AI produced / what we changed").

Production is not required this sprint, but we promote anyway so production never falls far behind before the A/B run after Sprint 4.

**The gap today:** nothing has merged since the Sprint 2 submission (Nov 17), and our core feature, **matching teams into an evening** (#17), doesn't exist yet. Without it the app signs people up but never tells them where to go. So matching is the sprint.

## 2. Sprint goal

An admin closes sign-ups, the app proposes a valid plan (AI first, our own rotation as fallback), the admin publishes it, and each team sees its evening on a **My Dinner** page.

## 3. Scope, owners, reviewers

Two working days, so the scope is deliberately small. **Target: everything merged Wed 3pm, submitted Wed 8pm.** The course deadline (Wed 11:59pm) is buffer only.

Reviewer rotation (new, so everyone reviews someone different from Sprint 2): **Nicola reviews Jason's work, Jason reviews Hanna's, Hanna reviews Nicola's.** The reviewer re-runs the tests, smoke-tests, approves and merges right away once CI is green. The author never merges their own pull request. Review within 2 hours during the day.

| # | Item | Owner | Reviewer (merges) | Needs first | Merged by |
|---|---|---|---|---|---|
| — | This plan and the new `docs/decisions.md` lines | Jason | Nicola | — | Mon night |
| 29 + 30 | Rule checker and fallback plan (one pull request, pure functions, contract 5.1) | Jason | Nicola | — | **Tue 12pm** (unblocks #17 and #33) |
| 17 | Matching: plan models, admin "Make plan → review → publish", demo seed for graders (contract 5.2) | Nicola | Hanna | contract 5.1 (build against it; merge after #29/#30) | Tue 8pm |
| 31 + 32 | Addresses to coordinates at sign-up, distances (one pull request, contract 5.3) | Hanna | Jason | — | Tue 4pm |
| 33 | AI plan proposal through OpenRouter (contract 5.4) | Hanna | Jason | #29/#30 merged, #31/#32 | Wed 12pm |
| 18 | My Dinner page with timed address reveal and map (contract 5.5) | Nicola | Hanna | #17 | Wed 1pm |
| 15 | Cancel before the matching; first waitlisted team moves up | Jason | Nicola | — | Tue 8pm |
| 64 | Gluten tags miss many breads and pasta shapes (small) | Jason | Nicola | — | Wed 12pm |
| 43 | `technical.md`: Sprint 3 update (matching as item 5, statuses) | Jason | Hanna | #33 | Wed 3pm |
| — | Run "Promote to production", check staging and production | Jason | — | everything merged | Wed 4pm |
| — | `docs/mgt656/sprints/sprint-3.md` report | Hanna | Jason | everything merged | Wed 6pm |
| — | Submission on the course site with grader notes | Hanna | — | report merged | Wed 8pm |

**Moved to Sprint 4** (their issues stay open and go into the Sprint 4 iteration):
- **#34 evaluation set:** a technical-challenge item ("an evaluation set run like tests"). It needs #33 first, and 2 days are too short to do it well.
- **#52 design pass:** touches every template, so it goes at the start of Sprint 4, once matching's templates exist.
- **#61 Wayback recipes:** the copyright question is still open; ask Kyle first.
- **#62 generate a new dish, #63 dish ideas follow-ups:** after matching, #63's "actual guests" rule can use the real plan.
- **#21 Friends, #22 Calendar export, #23 waitlisted team replaces a dropped one after matching, #24 email link:** Sprint 4, as planned. #25 (prepare production for the A/B run) is the first Sprint 4 task.

## 4. Timeline (all times ET)

- **Mon night:** Nicola approves and merges this plan. Everyone starts on the item that needs nothing else: Jason #29/#30, Nicola #17 (against contract 5.1), Hanna #31/#32.
- **Tue 12pm:** #29/#30 merged.
- **Tue 4pm:** #31/#32 merged.
- **Tue evening:** 10-minute check-in (time in the group chat); #15 and #17 merged by 8pm.
- **Wed 12pm:** #33 and #64 merged.
- **Wed 1pm:** #18 merged.
- **Wed 3pm:** `technical.md` merged.
- **Wed 4pm:** Jason promotes and checks both sites, then posts the results on the report pull request.
- **Wed 6pm:** report merged.
- **Wed 8pm:** Hanna submits.

## 5. Shared contracts (binding for all branches)

New app **`matching`**. Team ids below are `Team.pk`. A "course" is one of `"starter"`, `"main"`, `"dessert"` (the same keys as `Team.preferred_course`).

### 5.1 Rules and fallback (owned by #29/#30, `matching/rules.py`, pure Python, no database)

```python
Table = tuple[int, tuple[int, int]]          # (host team id, (guest team id, guest team id))
Plan = dict[str, list[Table]]                # {"starter": [...], "main": [...], "dessert": [...]}

def check_plan(team_ids: Sequence[int], plan: Plan) -> list[str]:
    """Human-readable rule violations; an empty list means the plan is valid."""

def fallback_plan(team_ids: Sequence[int], preferences: Mapping[int, str] | None = None) -> Plan:
    """A valid plan from a fixed rotation. Raises ValueError unless len(team_ids) is a multiple of 3 and at least 9."""
```

- **Rules:** every team hosts exactly one course and is a guest at the other two; three teams per table (one host, two guests); each course has `n/3` tables; every team id appears, and no unknown id; **no two teams meet twice**; at least 9 teams, a multiple of 3.
- `fallback_plan` may use `preferences` (team id → preferred course or `"no_preference"`) to choose which third of the teams hosts which course, but must always return a valid plan.
- **Tests:** `check_plan` catches each rule broken on its own; `fallback_plan` passes `check_plan` for **every multiple of 3 from 9 to 60** (acceptance criterion of #30), and the same input always gives the same plan.

### 5.2 Plan storage and admin flow (owned by #17, `matching/models.py`, `matching/views.py`)

- `MatchPlan`: `dinner` (FK), `status` (`draft` / `published`), `source` (`ai` / `fallback`), `notes` (text: why the fallback was used, if it was), `created_at`, `published_at` (null until published). At most one **published** plan per dinner.
- `Stop`: `plan` (FK), `course`, `host_team` (FK `Team`), `guest_teams` (M2M `Team`, exactly 2). `save_plan(dinner, plan: Plan, source, notes="") -> MatchPlan` stores a `Plan` after `check_plan` passes, and raises `ValueError` otherwise.
- **Who is matched:** teams of that dinner with status `REGISTERED` **and a partner** (`is_complete`). Waitlisted, cancelled and incomplete teams are left out.
- **Admin page** `/dinners/<pk>/plan/` (name `matching:plan`, `is_staff` only, others 403):
  - shows the count of complete registered teams, and a clear message if it isn't a multiple of 3 that is at least 9;
  - a "Make plan" button calls `propose_plan(dinner)` (5.4) once #33 is merged, and `fallback_plan` until then;
  - shows the draft, table by table, with team names and whether it came from the AI or the fallback;
  - "Publish", then the plan is read-only. Making a new plan replaces the old *draft* only.
- Link to it from the Django admin's dinner page or the dinner detail page (staff only).
- **Seed:** `seed` adds a demo dinner "Matching Demo" with 9 complete registered teams (fake `@example.com` users), one of them including `member@example.com`, and a published fallback plan, so graders can open the plan page and My Dinner straight away. It stays safe to run twice.

### 5.3 Coordinates and distances (owned by #31/#32)

- `Team.latitude`, `Team.longitude`: nullable `FloatField`s, added by a migration.
- `teams/geocode.py`: `geocode(address) -> tuple[float, float] | None` through **OpenStreetMap Nominatim**, called once at sign-up and when the address changes:
  - 5-second timeout and a real `User-Agent` (Nominatim's usage policy);
  - any failure returns `None`, and sign-up still succeeds;
  - the query is the address plus ", New Haven, CT" when no city is given.
  - A command `python manage.py geocode_teams` fills in missing coordinates (safe to run twice).
  - Tests mock the HTTP call.
- `matching/distances.py`: `distance_km(a, b)` (haversine) and `distance_matrix(teams) -> dict[tuple[int, int], float]`; a pair with missing coordinates has distance `None`.

### 5.4 AI plan proposal (owned by #33, `matching/ai.py`)

`propose_plan(dinner) -> tuple[Plan, str, str]` returns `(plan, source, notes)`:
- It sends the LLM through OpenRouter (the same `recipes/openrouter.py` client and time limits as dish ideas):
  - **only** team numbers (`1..n`, mapped to ids in our code), each team's preferred course, and the distance matrix in km rounded to 0.1;
  - **never names, emails or addresses**.
- It asks for JSON in the shape of `Plan` (with the team numbers), maps it back to ids and runs `check_plan`.
- If the reply is invalid or breaks a rule, it retries once with the violations listed. If that also fails, or on any error or timeout, it returns `fallback_plan` with `source="fallback"` and a short `notes` reason. The admin page always works.
- **Tests mock the LLM:** a valid plan, a rule-breaking plan then a valid one, two failures leading to the fallback, a timeout, and a check that the prompt contains no names or addresses.

### 5.5 My Dinner page (owned by #18, `matching`)

- `/dinners/<pk>/my-dinner/` (name `matching:my_dinner`): login required, and only for members of a matched team; others get 404, and before publishing the page shows "The plan isn't out yet".
- It shows:
  - the course we host and our two guest teams' dietary restrictions (from `Team.dietary_labels`);
  - our three stops in order (starter, main, dessert) with the course time and the host team's display name;
  - the after-party.
- **Address rule:** a host's address shows only to the teams eating there, and only from **30 minutes before that course** (`ADDRESS_REVEAL_MINUTES = 30` in settings); before that, "Address revealed at 5:30 PM". Our own address always shows. Tests check both rules with `timezone.now` patched.
- **Map:** Leaflet with OpenStreetMap tiles, markers only for stops whose address is already revealed and that have coordinates. Without coordinates there is no map, and the list still works.
- The team page links to it once a plan is published.

### 5.6 Cancel (owned by #15, `teams`)

- Either partner can cancel until `signup_deadline` (POST with CSRF, confirm step, no JavaScript needed).
- The team becomes `CANCELLED`. If it was `REGISTERED`, the first waitlisted team (contract 5.3 of Sprint 2: sign-up order) becomes `REGISTERED`, in the same transaction with the dinner row locked.
- After the deadline, cancelling is refused with a message. Tests cover both partners, the deadline, the promotion, and that a cancelled team frees the creator to sign up again.

## 6. Definition of done for every pull request

Same as `docs/sprint-2-plan.md` section 6:
1. Branch `<issue>-<short-name>` from the latest `main`.
2. Tests for every acceptance criterion and contract rule.
3. Full suite, `ruff check .` and `makemigrations --check` green on Postgres.
4. The human owner re-runs the tests and clicks through it in a browser.
5. Pull request with `Closes #N` and "What the AI produced / what we changed or rejected", written by the human; re-fetch it from the API to confirm it exists.
6. Request the reviewer and post the link in the group.
7. The reviewer merges.
8. The owner checks the feature on staging within the hour.

## 7. To-do lists

### Jason (delightful-crocodile, `kawaiibunny202`)
1. This plan (Mon night).
2. #29 + #30 rule checker and fallback, by Tue 12pm.
3. #15 cancel, Tue.
4. #64 gluten tags, Wed morning.
5. `technical.md` Sprint 3 update, Wed 3pm.
6. Promote to production and check both sites, Wed 4pm.
7. Review and merge Hanna's #31/#32, #33 and the report.

### Nicola (magnificent-aardvark, `nicode656`)
1. Review and merge this plan, Mon night.
2. #17 plan models and admin flow; build against contract 5.1 now, merge after #29/#30.
3. #18 My Dinner page, Wed 1pm.
4. Review and merge Jason's pull requests.
5. Assign the Sprint 3 issues and move them into the Sprint 3 iteration on the board.

### Hanna (stormy-zebra, `hannaroth`)
1. #31 + #32 coordinates and distances, Tue 4pm.
2. #33 AI plan proposal, Wed 12pm.
3. Sprint 3 report, Wed 6pm.
4. Submission, Wed 8pm.
5. Review and merge Nicola's #17 and #18.

## 8. Lines to add to `docs/decisions.md` (in this pull request)

See the table rows dated Nov 30.

## 9. Sprint 3 report (`docs/mgt656/sprints/sprint-3.md`, Hanna)

The course format:
- the sprint goal;
- what shipped, with links to closed issues and merged pull requests;
- what works on staging (and production);
- one agent lesson per person;
- backlog changes for Sprint 4.

As in Sprint 2, say plainly which flows were clicked through on the live sites and which only passed tests; Kyle's Sprint 2 feedback singled that out.

## 10. Submission and grader notes (Hanna, Wed by 8pm)

Same fields as Sprint 2: repo URL, staging URL, production URL, and grader access (login page, admin and member accounts from the seed).

**Add a note telling graders how to see matching**, because a plan needs at least 9 complete teams. Before submitting, either make sure the seed creates a demo dinner with 9 complete teams and a published plan (the member grader account in one of them), or explain in the notes how to make one. Recommendation: Nicola's #17 extends the seed, so graders can open the plan page and the member grader's My Dinner page straight away.
