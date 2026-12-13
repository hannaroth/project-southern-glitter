# Sprint 4: an app other people could run

**Sprint goal:** finish what makes the app something people would really use: organizers outside our team, a vibe in the matching, dish ideas for the guests who actually come, and a calendar file. Prove the AI matching with an evaluation set, and leave production clean and untouched for the A/B run.

**Status:** every committed story is merged on `main` and runs on staging. One finding changed our setup: the first real runs of the new evaluation set showed that our AI model had become too slow for our time limit. The cause and the fix are below. Sprint 4 went to production on Dec 11 (commit f81a526).

## What shipped

- **Organizers run their own dinners:** #81, PR #89 (Nicola). Staff can make any user an organizer on `/organizers/`. An organizer creates and edits a dinner on a "New dinner" page, sees its sign-ups and waitlist, and makes and publishes its matching plan, but only for their own dinners; other dinners and the Django admin stay closed. The team cap is optional now. One shared check, `can_manage_dinner`, decides who may manage a dinner.
- **Vibe check at sign-up, used in the matching:** #82, PR #88 (Nicola). A slider from "Candlelight and good conversation" to "Dancing on the tables", stored as 1 to 5. The AI sees each team's vibe as a number next to the team number (still no names, emails or addresses) and tries to seat similar vibes together. The rule checker and the fallback are unchanged.
- **Dish ideas for the teams that actually come:** #63, PR #85 (Jason). Only registered teams count for the diet restrictions now, so a waitlisted vegan team no longer empties everyone's recipe list. "Suggest others" starts again from the full pool instead of running dry, and the candidate query runs in the database.
- **Calendar export:** #22, PR #86 (Jason). `/dinners/<pk>/calendar.ics` with the three courses and the after-party, no addresses, linked from the team page.
- **Evaluation set for the AI matching:** #34, PR #87 (Hanna). Five made-up team lists around New Haven, from 9 teams close together to 18 teams where most want to host dessert. A staff-only page `/matching/evaluation/` scores our fallback rotation for free (km walked, longest walk, hosts who got their wished course) and has a "Run with AI" button per scenario, which saves the AI's plan next to the fallback. At most 20 AI runs a day, because each click costs a cent or two from our team key. The key lives only on Render, so the runs happen on the server, never on a laptop.
- **AI calls without "thinking":** PR #91 (Hanna). See "What we found" below.
- **A waitlisted team replaces a team that drops out:** #23, PR #90 (Hanna). After the plan is published, staff or the dinner's own organizer pick the team that drops out on the plan page; the first waitlisted team with a partner takes over all of its stops, so nobody else's evening changes.
- Also: the Sprint 4 plan with owners, timeline and the production freeze (PR #84), and the backlog stories for #81 and #82 (PR #83).

Not done, as planned: the stretch items Friends (#21) and the email sign-in link (#24). Wayback recipes (#61) and "generate a new dish" (#62) stay parked; the copyright question for Kyle is still open.

## What we found: our AI model had started to "think"

On Dec 7, the first "Run with AI" clicks on the evaluation page all ended after 20 seconds with "OpenRouter request timed out", even for 9 teams. One more try 1.5 hours later timed out too, so it wasn't a short outage. On Dec 2 the same model, `anthropic/claude-haiku-5.5`, had still answered in time.

OpenRouter's guide for the Claude 5.5 models gave the reason: Haiku 5.5 thinks before it answers by default (adaptive thinking, effort medium), which the models before it didn't. The thinking takes a different time on every call, so on Dec 2 it fit under our 20 seconds and on Dec 7 it didn't. Our answers are short JSON that our own rules check anyway, so the thinking only cost time and tokens. PR #91 sends every AI call with thinking off, a `max_tokens` limit and "fastest provider" routing; `OPENROUTER_REASONING` can turn thinking back on at a low effort without a code change, and the evaluation page shows which setting each run used.

None of our tests could have caught this, because they mock the AI. The evaluation set did, on its first real run.

After PR #91 was live on staging, we ran "9 teams close together" once with each setting on Dec 11:

| Setting | Calls · seconds | Result |
|---|---|---|
| Thinking off (default since PR #91) | 2 · 8.7 | Fast, but both plans broke our rules, so no valid plan |
| `OPENROUTER_REASONING=low` | 2 · 25.0 | Too slow again (timed out) |

So PR #91 fixed the speed but not the quality: without thinking the model is quick but its plans don't pass our checks, and with even a little thinking it is too slow again. In both cases the dinner still gets a working plan, because our fixed rotation takes over whenever the AI's plan is missing or invalid. Next we want to try a different model or a shorter prompt, and measure it with the same evaluation page.

## What works on staging and production now

Staging: https://running-dinner-staging.onrender.com
Production: https://yale-running-dinner.onrender.com

On **staging**, every item above is live. Checked there:
- **Evaluation page** as admin (Dec 7): all five scenarios show the fallback's score without an AI call, for example about 66 km walked in total for 12 teams in two neighbourhoods; "Run with AI" saves a run with its model and time.
- **Organizer role, vibe check, dish ideas and calendar file:** checked by their authors and reviewers before merging (see the pull requests).

On **production** (Dec 11, public pages only): the home page lists the dinner, and `/organizers/` answers "Not allowed" to a visitor who isn't logged in, which shows the Sprint 4 code is live.

A/B clean-up (#25) is not done yet. At 7:15 pm on Dec 11, `/c6a680e/stats` on production already showed 357 and 345 impressions, far more than our own visits, so this may be the real A/B data. We check Kyle's announcement before anything is deleted.

Grader accounts are the same as in Sprint 3 (`admin@example.com`, `member@example.com`); the passwords are in our submission notes. To see the new parts as admin: the plan page of the Matching Demo dinner links to the evaluation page; `/organizers/` makes a user an organizer.

## Working with our agents

- **Hanna:** My agent built the evaluation set exactly as asked, and all its tests passed, but every test mocked the AI. The first real click on staging showed that our model had become too slow, something no test could have seen. Lesson: an AI feature needs a cheap, repeatable check against the real model, and the evaluation page has become that check. A second lesson is about process: most of our Sprint 4 pull requests each added a row at the end of `docs/decisions.md`, so every merge gave the next one a conflict in the same place. Next time, one person adds the decision rows, or we merge in a fixed order.
- **Jason:** My agent built the calendar file and the dish-idea fixes, and every merge from other pull requests conflicted in `docs/decisions.md` or `dinners/views.py`; merging `main` into the branch and re-running the full suite each time took about 10 minutes. Lesson: write down fixed dates for promotion, because nothing reminded us of the Dec 10 promotion and it happened a day late.
- **Nicola:** I had one Claude Code session coordinate cheaper Sonnet agents, each building one issue in its own copy of the repo, with a separate agent checking each result before any pull request. For #81, the builder's 608 tests all passed, but an independent Opus reviewer told to "try to break it" found that an organizer who also plays could move the dinner date to see other teams' home addresses early. Lesson: an agent's own tests only show what it already thought of, so for anything touching permissions or privacy, a separate, adversarial review by a stronger model is worth the extra time.

## What comes next

- **Production:** Sprint 4 went to production on Dec 11 (commit f81a526) and stays untouched until Kyle says the A/B run is over.
- **AI matching:** try another model or a shorter prompt and compare it with the fallback on the evaluation page.
- **Final submission, Dec 18:** `technical.md` complete (Jason) and `docs/mgt656/retrospective.md`, with a paragraph from each of us and the A/B result.
- **Open in the backlog:** Friends (#21), email sign-in link (#24), Wayback recipes (#61), generate a new dish (#62).
