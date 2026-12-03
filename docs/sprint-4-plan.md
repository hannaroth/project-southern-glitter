# Sprint 4 plan: team southern-glitter

Written Thu Dec 3, 2026 (Jason, drafted with Claude Code). Covers Sprint 4, the final sprint: Thu Dec 3 to **Fri Dec 11, 11:59pm ET**, then the A/B run on production and the final submission on **Fri Dec 18**. Read this together with `AGENTS.md`, `docs/backlog.md`, `docs/decisions.md` and `docs/sprint-3-plan.md` (its contracts 5.1 to 5.6 still apply).

**For AI agents:** `AGENTS.md` still governs how you work (one issue at a time, branch per issue, tests, no secrets, never push to `main`, never merge). This file adds the Sprint 4 specifics: who owns what, in which order, and the freeze rules in section 5.

---

## 1. What Sprint 4 is graded on

From the assignment ("Project: Sprint 4 - Final Sprint", 15 points) and the [requirements repo](https://github.com/yale-mgt-656-fall-2026/project-requirements):

- our **features and technical-challenge items are finished and on production**;
- `docs/mgt656/technical.md` is complete;
- `docs/mgt656/sprints/sprint-4.md` is on `main`;
- after the deadline, **the bot makes the A/B run against production**. Production must stay up and unchanged through the announced window. Kyle reads `preferred` from `/c6a680e/stats` right after the run, and that value is graded (10 of the 60 project points).

The final submission (60 points: 20 app, 20 technical challenge, 10 A/B, 10 process and docs) also needs `docs/mgt656/retrospective.md`, and we are graded on what is on `main` at the deadline.

## 2. Sprint goal

Finish what makes the app something people would really use (organizers outside our team, a vibe in the matching, dish ideas for the real guests, a calendar file), prove the AI matching with an evaluation set, and leave production clean and untouched for the A/B run.

## 3. Scope, owners, reviewers

Reviewer rotation (new again, so everyone reviews someone different from Sprint 3): **Hanna reviews Jason's work, Nicola reviews Hanna's, Jason reviews Nicola's.** The reviewer re-runs the tests, smoke-tests, approves and merges as soon as CI is green. The author never merges their own pull request.

| # | Item | Owner | Reviewer (merges) | Needs first | Merged by |
|---|---|---|---|---|---|
| — | This plan | Jason | Hanna | — | Fri Dec 4 |
| 81 | Organizers create and manage their own dinners | Nicola | Jason | — | Tue Dec 8 |
| 82 | Vibe check at sign-up, used in the matching (new `decisions.md` row) | Nicola | Jason | — | Mon Dec 7 |
| 63 | Dish ideas: only teams that come, "suggest others" doesn't run dry, lighter query | Jason | Hanna | — | Mon Dec 7 |
| 22 | Calendar export (`.ics`, no addresses) | Jason | Hanna | — | Wed Dec 9 |
| 34 | Matching evaluation set (saved team lists, AI vs fallback, run like tests) | Hanna | Nicola | #82 merged, so the prompt is final | Wed Dec 9 |
| 23 | A waitlisted team replaces a team that drops out after matching | Hanna | Nicola | #81 (uses the same "who may manage this dinner" check) | Wed Dec 9 |
| 25 | Prepare production for the A/B run (section 5) | Jason | Hanna | everything merged | Fri Dec 11 |
| 43 | `technical.md` final (all items, statuses, how to see each working) | Jason | Hanna | #34 | Thu Dec 10, 3pm |
| — | Run "Promote to production", check staging and production | Jason | — | everything merged | Thu Dec 10, 6pm |
| — | `docs/mgt656/sprints/sprint-4.md` report | Hanna | Jason | everything merged | Fri Dec 11, 12pm |
| — | `docs/mgt656/retrospective.md`: each of us writes a paragraph; Jason assembles | Jason | Nicola | sprint-4.md | Fri Dec 18, 12pm |
| — | Submissions on the course site with grader notes (Sprint 4 on Dec 11, final on Dec 18) | Hanna | — | report merged | Fri Dec 11, 8pm |

**Stretch, only if everything above is merged early:** #21 Friends (Nicola), #24 email sign-in link (Hanna). Neither is needed for the grade; the requirements ask for "about three technical items done well", and we have five. Anything not finished stays open in the backlog and is listed as such in the sprint report.

**Parked:** #61 Wayback recipes and #62 "generate a new dish" (copyright question for Kyle is still open; #62 needs #63). Nobody starts them.

## 4. Timeline (all times ET)

- **Thu Dec 3:** Jason posts this plan; Hanna and Nicola reply with changes or "ok". Everyone starts on the item that needs nothing else: Nicola #82, Jason #63, Hanna #34's saved scenarios.
- **Mon Dec 7:** #82 and #63 merged. 10-minute check-in (time in the group chat).
- **Wed Dec 9, 12pm: feature freeze.** Everything in the table above is merged by Wed 8pm at the latest. After the freeze only fixes for bugs found on staging.
- **Thu Dec 10, 3pm:** `technical.md` final. **6pm:** Jason promotes to production and checks both sites.
- **Fri Dec 11, 12pm:** sprint-4.md merged. Production clean-up (section 5). Submit by 8pm; the course deadline (11:59pm) is buffer only.
- **Fri Dec 11 to the A/B window:** production frozen (section 5).
- **Fri Dec 18:** retrospective merged and final submission.

## 5. Production freeze and A/B run

The bot visits `/c6a680e` on production as fresh visitors during an announced window of a few hours, then Kyle reads `/c6a680e/stats`. To not spoil it:

1. **Last deploy to production: Thu Dec 10 evening.** After the Sprint 4 submission nobody runs "Promote to production" until Kyle says the A/B run is over. Merging to `main` is fine, because only staging follows `main`, but the **production branch must not move**.
2. **Our own visits count.** Every check of `/c6a680e` on production adds an impression. So nobody opens it on production after the clean-up, and the site checks on Dec 10 can use the other pages.
3. **Clean-up (#25), Fri Dec 11, after the last check:** delete all rows under Admin → Abtest impressions and Abtest clicks on production, then open `/c6a680e/stats` once (a JSON page, it adds nothing) and confirm both variants show 0 impressions and 0 clicks.
4. **Production must be awake:** a free Render service sleeps when idle; the bot wakes it first, so this is fine. Don't change environment variables on Render during the window.
5. **After the run:** read `/c6a680e/stats` and put the result in the retrospective.

## 6. Rules that don't change

Reviewed pull requests with `Closes #N` and "What the AI produced / what we changed or rejected" (the human fills it in); no secrets in git; migrations only; tests never call a real service; the A/B routes `/c6a680e` and `/c6a680e/stats` stay untouched unless the issue is about them.
