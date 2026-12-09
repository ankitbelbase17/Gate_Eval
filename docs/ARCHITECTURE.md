# Architecture

The main implementation follows the reference's refund-agent evaluation pattern with the runtime stack. The [reference repository](https://github.com/Mohamad-Hachem/LangChain_Agent_Evaluation_System) is credited for the architecture.

```mermaid
flowchart TD
    D[Eight DeepEval Goldens] --> Loop[EvaluationDataset.evals_iterator]
    Env[python-dotenv configuration] --> O[OpenAI agent and judge models]
    Loop --> A[LangChain create_agent]
    O --> A
    A <--> M[LangGraph InMemorySaver / thread_id]
    A <--> T[Purchase lookup / date / pricing / simulated ticket]
    A --> R[Pydantic reply and model messages]
    A -. CallbackHandler .-> Trace[DeepEval execution trace]
    Trace --> TM[Task completion / efficiency / plan quality / plan adherence]
    R --> TC[LLMTestCase with actual and expected tool calls]
    TC --> OM[Argument correctness / tool correctness / GEval]
    TM --> Reports[Two framework results and combined JSON]
    OM --> Reports
```

## Runtime and memory

`pyproject.toml` requires Python 3.12+ and all requested libraries. `.python-version` selects the development minor version and `uv.lock` records dependencies. `uv sync --locked` installs without changing the lockfile.

Each `SupportConversation` owns one `ReturnDesk`, one `InMemorySaver`, a generated thread ID and a LangChain agent. Every invocation submits only the new user message with `configurable.thread_id`; LangGraph restores earlier messages and checkpoints the updated state. The serializer explicitly allows the Pydantic `SupportReply` type.

The chat loop reuses the conversation. Evaluation creates a separate conversation for each golden, so no case inherits another case's history or simulated tickets. Memory lasts only for the current process. A deployed application would use durable checkpointing and authenticated session-to-thread mapping.

## Typed tools and output

The four actual `@tool` callables are `find_customer_orders`, `read_policy_date`, `price_return_items`, and `create_return_ticket`. Pricing and ticket inputs contain nested Pydantic `ReturnItem` objects. `ToolStrategy` validates the final `SupportReply(answer, conversation)` response.

Pricing verifies the customer, item existence, future dates and the inclusive 30-day window, then calculates an integer-cent total. Ticket creation requires a previously approved amount and item set. Retrying the same approved action returns its original ticket.

This is a fictional store. A claimed handle is not authentication. Requested-item scope and quote-only behavior are prompted and evaluated, not enforced through an independently authenticated intent. All tickets are simulations. Business idempotency is conversation-scoped, not durable across restarts.

## Genuine DeepEval evaluation

Eight `Golden` objects contain inputs, reference outcomes and expected `ToolCall` inputs. The policy date is fixed at 2026-12-09 to avoid fixture/expectation drift.

Stage one passes four trajectory metrics to `evals_iterator` and the actual DeepEval LangChain `CallbackHandler` to each invocation. The agent provides a brief observable action summary for plan evaluation; private chain-of-thought is not captured.

The generator returns an `EvaluationResult` through `StopIteration.value`. GateEval captures it rather than depending on the framework's private global test-run manager. The locked framework version and integration tests verify this behavior.

Stage two constructs `LLMTestCase` objects from the same responses. Observed arguments come directly from `AIMessage.tool_calls`, with matching `ToolMessage` outputs attached. They are not reconstructed from goldens or normalized tool-side logs. The structured-response formatting tool is excluded from business-tool evidence.

DeepEval `evaluate` applies argument correctness, exact tool correctness and `GEval`. The assistant is not run again. Tool correctness is deterministic here because no available-tool selection judge is requested; it checks exact calls and inputs. The other six metrics use the configured OpenAI judge.

Both stages disable cache reuse and inspector prompting. Individual calls are sequential. A scenario passes only when all seven metric results are present, successful and error-free. `--fail-on-gate` exits 2 for a failed scenario.

## Evidence and limits

Completed agent evidence is written before advancing the iterator to judge that execution. Each run also saves the two DeepEval result objects and a combined report with model IDs, dependencies, date and dataset/fixture/prompt fingerprints. Missing or unpairable framework results raise errors instead of being counted as passes.

Eight synthetic single-turn cases do not establish production reliability. LLM judges may disagree or vary; metrics are not statistically independent. There is no held-out dataset, multi-turn conversation benchmark, real identity provider, durable payment ledger or hard global spending cap.

The older deterministic diagnostics and dashboard remain accessible through separate commands. Their custom checks and SQLite reports are not the primary DeepEval pipeline.
