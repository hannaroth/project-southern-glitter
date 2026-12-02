# Sprint 3: matching teams into an evening

**Sprint goal:** an admin closes sign-ups, the app proposes a valid plan (AI first, our own rotation as fallback), the admin publishes it, and each team sees its evening on a **My Dinner** page.

<!-- TODO (Wed, after Jason's site check): one status line, e.g. "Done / Partly done: ..." with the commit on staging and production. -->
**Status:** In progress (draft, Tue Dec 1). Final status after everything is merged and Jason's site check on Wed.

## What shipped

<!-- TODO (Wed): move items from "In review" to "Merged" and add PR numbers. -->
Merged:
- Sprint 3 plan, shared contracts and decisions: PR #66
- Matching rules and fallback plan: #29 and #30, PR #67. `check_plan` lists every broken rule (each team hosts once and is a guest twice, three teams per table, no two teams meet twice, at least 9 teams and a multiple of 3), and `fallback_plan` is a fixed rotation tested for every team count from 9 to 60.
- Addresses to coordinates and distances: #31 and #32, PR #73. Each address is looked up once at sign-up through OpenStreetMap Nominatim (5 s timeout, and a failure never blocks sign-up), `geocode_teams` fills in missing coordinates, and `distance_matrix` gives the km between teams.
- AI plan proposal through OpenRouter: #33, PR #74. The AI sees only team numbers, preferred courses and distances, never names, emails or addresses. Our rules check every reply; a broken plan is retried once, then the fallback is used.
- `technical.md`: matching as technical-challenge item 5, PR #75 (#43)
- Look and feel, part 1 (header, colour scheme, navigation): PR #71 (#52)

In review:
- Matching plan storage, admin page "Make plan → review → publish" and a demo dinner for graders: #17, PR #72 (changes requested on Dec 1: the "Make plan" button must call the AI from #33, not only the fallback)
- Cancel before the matching, with the first waitlisted team moving up: #15, PR #68
- Gluten tags for breads and pasta shapes: #64, PR #69
- `check_plan` reports malformed input instead of raising: PR #70 (#29)

Not started yet:
- My Dinner page with the timed address reveal and map: #18

## What works on staging and production now

Staging: https://running-dinner-staging.onrender.com
Production: https://yale-running-dinner.onrender.com

<!-- TODO (Wed, from Jason's check after the promotion): for each flow say where it was clicked through (staging / production) and what only passed tests. Kyle's Sprint 2 feedback asked for this. -->
- To be filled in after the promotion and site check on Wed.

## Working with our agents

<!-- One concrete thing per person: what worked or didn't, and what you changed. Jason and Nicola: please add yours by Wed 12pm. -->
- **Hanna:** Claude Code built #33 (AI matching) exactly to contract 5.4 before Nicola's #17 existed, and both pull requests passed their own tests and agent reviews. But neither agent connected the two: the "Make plan" button still used only the fallback rotation. The human review against the sprint plan caught it on #72. Lesson: when a feature is split across pull requests, the contract should say who wires the pieces together, and the reviewer should check the plan, not just the diff.
- **Jason:** TODO
- **Nicola:** TODO

## Backlog changes for Sprint 4

<!-- TODO (Wed): add anything that didn't make it this sprint (e.g. #18 or #52 part 2, if they slip). -->
- **Evaluation set for AI matching (#34)** moved to Sprint 4. It is a technical-challenge item ("an evaluation set run like tests") and needs #33 first; two days were too short to do it well.
- **Design pass (#52):** part 1 (header, colours, navigation) shipped in Sprint 3; part 2 (dinner cards, forms, phone-width check) follows.
- **Better recipes through the Wayback Machine (#61)** waits for Kyle's answer on copyright.
- **Generate a new dish (#62) and dish-idea follow-ups (#63)** come after matching, so #63's "actual guests" rule can use the real plan.
- **Friends (#21), calendar export (#22), a waitlisted team replacing one that drops out after matching (#23) and the email login link (#24)** stay in Sprint 4 as planned.
- **Preparing production for the A/B run (#25)** is the first Sprint 4 task: delete our own test visits on production before the run.
