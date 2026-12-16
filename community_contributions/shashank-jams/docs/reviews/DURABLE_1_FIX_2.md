# Code review: DURABLE Phase 1, second round of fixes (after DURABLE_1_FIX)

I read these in full: `agent/tests/test_tracing.py`, `conftest.py`, `docs/CODE_STANDARDS.md` and `.claude/agents/code-review-agent.md`. I also read `docs/reviews/DURABLE_1_FIX.md`. I loaded `superpowers:requesting-code-review` for the reviewer template only and did not dispatch anyone.

## Critical / Important / Minor

None.

## Earlier findings (DURABLE_1_FIX)

- **Important 1 is fixed.**
  - `test_tracing.py:13-20` defines its own `EXPORTED` tuple. The `exported` fixture (`:29-35`) uses it, and so does the `not in os.environ` loop in the test (`:101-102`). `LIVE` is no longer imported.
  - If a name drops out of `conftest.py:36-43`, `exported` still sets it to `live-value` and `no_live_services` no longer removes it. The loop then fails on that name.
  - This works for all six names, `DATABASE_URL` included, which the old test never checked.
  - Your run matches this: with `OPENROUTER_API_KEY` commented out, 1 failed and 4 passed.
- **Process gap, rule 14:** reworded word for word as proposed (`CODE_STANDARDS.md:16`).
- **Process gap, new Check line:** added word for word (`code-review-agent.md:38`).

## Declined to judge

- Test ordering under a randomiser such as pytest-randomly: none is installed, as far as the files I read show. Even so, `no_live_services` removes the keys again for each test, so a module-scope `exported` that outlives this one test can't leak into the others.

## Verdict

**Ready to proceed. Phase 1 can be ticked.** Every finding from DURABLE_1 and DURABLE_1_FIX is closed, and the guard test now fails when the fixture loses a name.
