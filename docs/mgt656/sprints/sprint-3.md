# Sprint 3: matching teams into an evening

**Sprint goal:** an admin closes sign-ups, the app proposes a valid plan (AI first, our own rotation as fallback), the admin publishes it, and each team sees its evening on a **My Dinner** page.

**Status:** Done on staging. Every committed story is merged, and the whole flow was clicked through on staging on Dec 2: AI plan, publish, My Dinner. One finding changed our setup: the small model we used since Sprint 2 couldn't produce valid matching plans, so both environments now use a stronger model at about the same price (details below).
Jason promoted `main` (`a3cf06a`) to production on Dec 2, so production runs the same code as staging.

## What shipped

- **Matching rules and fallback plan:** #29 and #30, PR #67, hardened in PR #70. `check_plan` lists every broken rule: each team hosts once and is a guest twice, three teams per table, no two teams meet twice, and at least 9 teams in a multiple of 3. `fallback_plan` is a fixed rotation tested for every team count from 9 to 60.
- **Addresses to coordinates, and distances:** #31 and #32, PR #73. Each address is looked up once at sign-up through OpenStreetMap Nominatim, with a 5 s timeout; a failure never blocks sign-up. `geocode_teams` fills in missing coordinates, and `distance_matrix` gives the km between teams.
- **AI plan proposal through OpenRouter:** #33, PR #74. The AI sees only team numbers, preferred courses and distances, never names, emails or addresses. Our rules check every reply; a broken plan is retried once, then the fallback is used.
- **Matching for admins:** #17, PR #72. Plans are stored, and the staff page `/dinners/<pk>/plan/` has "Make plan → review → publish", showing whether the plan came from the AI or the fallback. The seed adds a "Matching Demo" dinner with 9 complete teams for graders. Hanna's review asked for "Make plan" to call the AI from #33 (it only used the fallback), and for the AI call to run outside the database lock; both were fixed before merging.
- **My Dinner page with the timed address reveal and map:** #18, PR #78. Each team sees its three stops, the guests' diets for the course it hosts, the after-party and a Leaflet map. Other hosts' addresses appear only to the teams eating there, from 30 minutes before each course.
- **Cancel before the matching:** #15, PR #68. The first waitlisted team moves up.
- **Gluten tags** for breads, pasta shapes and grains: #64, PR #69.
- **Look and feel:** #52, PR #71 (header, colours, navigation) and PR #79 (dinner cards with course times, form cards, a one-row phone header). Screenshots are in `docs/mgt656/sprints/img/`.
- Also: the Sprint 3 plan, contracts and decisions (PR #66) and `technical.md` with AI matching as technical-challenge item 5 (#43, PR #75).

## What works on staging and production now

Staging: https://running-dinner-staging.onrender.com
Production: https://yale-running-dinner.onrender.com

Clicked through on **staging** on Dec 2 (Hanna, with her agent):
- **Geocoding:** a team added with the address "165 Whitney Ave" got coordinates right away (41.3173, −72.9199). The test team was deleted afterwards.
- **AI matching:** on the Matching Demo dinner, "Make plan" with `google/gemini-2.5-flash-lite` broke our rules in 2 of 2 tries. The fallback was used, and the page said why. After switching `OPENROUTER_MODEL` to `anthropic/claude-haiku-5.5`, every try gave a valid AI plan within the time limit. That AI plan is now published, and the plan page says "Source: AI proposal".
- **My Dinner** as `member@example.com`:
  - we host the starter, with our guests' diets;
  - main and dessert show "Address revealed at 7:00 PM / 8:30 PM";
  - the after-party is listed;
  - the map shows our home and the after-party.
- **Dish ideas with the new model:** a vegetarian main-course team got three dishes from three countries with reasons and a shopping list.
- **Team sign-up and cancel:** a test sign-up was made and then cancelled with the new cancel button.

Merged and covered by tests, but not clicked through on the live sites: the new gluten tags, a waitlisted team moving up after a cancel, and the phone-width layout of #79 (checked by Nicola locally at 375 px).

Checked on **production** after the promotion (Dec 2, about 8pm): the home page with the new design and the Matching Demo dinner, a dinner page, the login page and `/c6a680e/stats` all load. The logged-in flows (plan page, My Dinner, dish ideas) were clicked through on staging only. Production uses the same AI model (`anthropic/claude-haiku-5.5`); its demo plan comes from the seed's fallback rotation, because deploys never call the AI.

## Working with our agents

- **Hanna:** Claude Code built #33 (AI matching) exactly to contract 5.4 before Nicola's #17 existed, and both pull requests passed their own tests and agent reviews. But neither agent connected the two: the "Make plan" button still used only the fallback rotation. The human review against the sprint plan caught it on #72. Then a click-through on staging showed that our cheap model never produced a valid plan, which no test could catch because the tests mock the AI. Lessons: a contract should say who wires the pieces together, and an AI feature needs a check against the real model, not just mocked tests.
- **Jason:** Nicola's review of my rule checker (#67) caught that `check_plan` could crash if the AI sent back bad JSON, like a string instead of a team number. My agent had only tested the clean cases, so we fixed it in #70 before the AI matching relied on it. Now I ask my agent to write tests for malformed input too, not just the happy path, whenever the code reads something an AI wrote.
- **Nicola:** The agents delivered every issue to its acceptance criteria, with tests passing and reviews clean, but that didn't make the app ready to use. When I went through it myself as a student and as an organizer, comparing it with our Lovable prototype, I found gaps no issue had asked for. The plain design undercut trust, so I pulled the design pass (#52) back into Sprint 3. Admins could only create dinners in the Django admin, and sign-up had no vibe check, so I added #81 and #82 to Sprint 4. Lesson: the agents check what we asked for; a human still has to check what we actually need to launch, by using the app end to end, and turn the gaps into issues.

## Backlog changes for Sprint 4

- **AI model:** switched to `anthropic/claude-haiku-5.5` for matching and dish ideas on Dec 2, about the same price (`docs/decisions.md`). The **evaluation set for AI matching (#34)** now has a clear first job: measure how often each model's plan is valid, and how far teams walk compared with the fallback.
- **Dish ideas for the actual guests (#63):** until now, dish ideas use the restrictions of all teams signed up for a dinner. On the Matching Demo dinner that leaves no starter recipes (one team is vegan). Now that plans exist, #63 can use only the guests at our table.
- **New from Nicola's end-to-end check:** creating dinners outside the Django admin (#81) and a "vibe check" at sign-up (#82).
- **Better recipes through the Wayback Machine (#61)** waits for Kyle's answer on copyright; **generate a new dish (#62)** comes after #63.
- **Friends (#21), calendar export (#22), a waitlisted team replacing one that drops out after matching (#23) and the email login link (#24)** stay in Sprint 4 as planned.
- **Preparing production for the A/B run (#25)** is the first Sprint 4 task: delete our own test visits on production before the run.
