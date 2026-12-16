# Code review: DURABLE Phase 1 fixes (after DURABLE_1)

I read the diff in `/private/tmp/claude-501/s/867049544944/scratchpad/durable_1_fix.diff`. I also read these files in full: `agent/tests/test_tracing.py`, `agent/tests/test_cli.py`, `conftest.py`, `agent/models.py`, `.env.example`, rule 14 of `docs/CODE_STANDARDS.md`, and lines 3 and 17-18 of `docs/STATUS.md`. To check how Langfuse picks its host, I read `langfuse/_client/client.py:341-343` in the installed package. Phase 2 and 3 work is out of scope.

## Important

**1. Important 1 is fixed only in part. The test still passes if `LIVE` loses a name, which was the failure scenario DURABLE_1 gave.**

- **Where:** `agent/tests/test_tracing.py:170` (`from conftest import LIVE`), the `exported` fixture at `:181-187`, and the test at `:251-256`.
- **The defect:** the `exported` fixture sets only the names in `LIVE`, and the test checks only the names in `LIVE`. So if a name is dropped from `LIVE`, the test stops setting it and stops checking it at the same time.
- **Failure scenario:** someone removes `"OPENROUTER_API_KEY"` from `conftest.py:40`.
  - `exported` no longer sets the key, and `no_live_services` no longer removes it.
  - If the developer's shell has no key, `models.model()` still raises `KeyError: 'OPENROUTER_API_KEY'` at `models.py:33`, so the test stays green.
  - The same happens if either Langfuse key is dropped: `traced` still returns `{}` because both keys must be set. Dropping `DATABASE_URL` is never checked at all.
  - Once the student exports the key, a test that forgets its stub model reaches OpenRouter again.
- **What does work now:** removing the fixture, or making it non-autouse, does make the test fail. The `exported` fixture runs at module scope, and pytest sets up wider-scoped fixtures first. I was wrong in DURABLE_1 to say the suggested fix also caught a shrinking `LIVE`.
- **Fix:** give the test its own literal list of names, so it doesn't depend on the fixture it is checking:
  ```python
  EXPORTED = ("DATABASE_URL", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY",
              "OPENROUTER_API_KEY", "MODEL_BASE_URL", "MODEL_API_KEY")
  ```
  Use `EXPORTED` in both `exported` and the `not in os.environ` loop, and stop importing `LIVE`.

## Minor

None.

## Earlier findings (DURABLE_1)

- **Important 1:** partly fixed, as described above. Removing the fixture or its autouse is now caught; a name dropped from `LIVE` is not.
- **Important 1's process gap:** merged into rule 14 (`CODE_STANDARDS.md:320`). Its wording still allows the self-referencing test (see Process gaps).
- **Minor 1:** fixed. `Raising` now raises on start, end and error for chains, chat models and tools (`test_tracing.py:208-211`).
- **Minor 2:** fixed. The stub records the call and `test_cli.py:132` asserts `("dotenv", {"override": True})`. If `load_dotenv` is removed from `agent/__main__.py`, that test fails.
- **Minor 3:** fixed. `.env.example` lists `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL` and `DATABASE_URL`. An empty `LANGFUSE_BASE_URL=` is safe: Langfuse reads it with `or` and falls back to the default host (`client.py:341-343`).
- **DURABLE_1 asked for STATUS updates:** done. Line 3 marks Phase 1 done, and lines 17-18 describe tracing, where `.env` is loaded, and the fixture. Both match the code.

## Process gaps

- **Important 1:** rule 14 says the test "sets the keys itself", but it doesn't say the list must be the test's own. Proposed wording: "A test of that fixture sets the keys itself first, from its own list and never the fixture's, at a wider scope, so it fails if the fixture goes or drops a name, whatever the shell or `.env` holds."
- **New Check line for the agent file:** "Does a test of a guard take its cases from the guard's own data (a list, a table, a constant)? If so, it cannot fail when that data loses an entry."

## Verdict

**Not ready to tick yet. The fix is a few lines.** Everything else from DURABLE_1 is fixed and the docs match the code. Give `test_exported_keys_never_reach_a_test` its own list of names and update rule 14, then Phase 1 is ready.

## What was done

- Important 1: the test has its own `EXPORTED` list, used by `exported` and by the check, and no longer imports `LIVE`. With `OPENROUTER_API_KEY` commented out of `LIVE`, the test fails; restored, it passes.
- Process gaps: rule 14 reworded as proposed; the Check line added to `.claude/agents/code-review-agent.md`.
