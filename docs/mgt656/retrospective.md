# Retrospective

Team southern-glitter, running-dinner app for Yale and New Haven. Written together after Sprint 4.

## What went well

- **Rules first, AI second.** Our own code decides what a valid dinner plan is (`check_plan`), and a fixed rotation always works as the fallback. So the AI could fail, time out or be swapped for another model and the app still gave teams a working evening.
- **Small pull requests with a reviewer, CI and a plan.** Every change was one issue, one branch and a green `tests` check before a teammate merged it. The sprint plans (owners, a reviewer rotation, a freeze time) kept three people working on the same files without losing work.
- **An evaluation page, not only tests.** In Sprint 4 the first real run of the evaluation set showed that our model had started to think before answering and no longer fit our 20-second limit. Every test had passed because every test mocked the AI.

## What we would do differently

- Test the real AI early and cheaply, on a page built for it, instead of in the last sprint.
- Set fixed dates in a calendar for hand-offs. Our production promotion planned for Dec 10 happened on Dec 11 because nothing reminded us.
- Agree on one person adding rows to `docs/decisions.md`, or a merge order. Almost every Sprint 4 pull request conflicted in that one file.
- Keep our A/B test visits off production from the start: our own checks of `/c6a680e` add to the counts, and there is no practice run.

## How working with AI agents changed

At the start, one agent built one thing and we read its summary. By the end we used agents in roles: builders for single issues, a separate agent to review each result, and agents to merge `main` into branches, re-run the suite and write the pull request text, with a person still approving and merging. The biggest lesson is that an agent's own tests only show what it already thought of: the independent review of the organizer role found an early-address leak that 608 passing tests had missed. We also learned to write the rules (no secrets, one issue per branch, never merge your own pull request) into `AGENTS.md`, so every agent follows them.

## A/B test

The test page is `/c6a680e` with its numbers at `/c6a680e/stats`. Kyle's bot visits production after Sprint 4 and the `preferred` value is read from `/c6a680e/stats`. On Dec 11 evening, before we touched anything, the production stats already showed "kudos" with 357 impressions and 278 clicks against "thanks" with 345 impressions and 37 clicks. We did not delete any of it.
