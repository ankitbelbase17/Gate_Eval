# Validation

Verified locally on Python **3.12.10**, Windows. `uv sync` installed the full runtime stack and generated `uv.lock`. **51 tests pass**, including nine tests of the new reference-style stack.

Verified checks:

- Eight actual DeepEval goldens with reference tool arguments.
- Seven actual DeepEval metric classes.
- Four decorated LangChain tools with nested Pydantic schemas.
- LangGraph message retention over two turns and isolation between conversations.
- The actual LangChain graph executing the four-tool workflow with scripted model output.
- The actual DeepEval callback and two-stage evaluation generating 56 score records from eight agent executions without rerunning the agents.
- Exact tool correctness rejecting a changed refund amount argument.
- Approved pricing validation and session-scoped ticket idempotency.
- Existing deterministic, CLI, SQLite and HTTP tests.

No real OpenAI evaluation scores are claimed. Tests use scripted assistant and judge implementations and do not spend API credit. A fresh local key is required to verify provider access, real model behavior and judge results.

```powershell
uv sync --locked
uv run python -m unittest discover -v
```

GitHub Actions is configured for Python 3.12 and 3.13. Hosted jobs have not been run from this workspace. The earlier dashboard's deterministic fixture scores are separate from the primary DeepEval results.
