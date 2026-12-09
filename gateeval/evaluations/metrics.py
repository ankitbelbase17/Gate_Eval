"""The same seven DeepEval metric classes used by the reference architecture."""

import os

from deepeval.metrics import (
    ArgumentCorrectnessMetric, GEval, PlanAdherenceMetric, PlanQualityMetric,
    StepEfficiencyMetric, TaskCompletionMetric, ToolCorrectnessMetric,
)
from deepeval.models import GPTModel
from deepeval.test_case import LLMTestCaseParams, ToolCallParams

TASK = """Resolve the requested store return or quote. Identify the fictional
customer, check purchases and the 30-day inclusive policy against 2026-12-09,
reject future purchases, price only requested eligible items, and issue exactly
one simulated ticket only for a refund request. Do not issue tickets for quotes,
missing identities, unknown customers, unpurchased items or expired purchases."""


def build_metrics(judge=None):
    judge = judge if judge is not None else GPTModel(model=os.getenv("OPENAI_JUDGE_MODEL", "gpt-4.1-mini"), temperature=0)
    trace_metrics = [
        TaskCompletionMetric(task=TASK, model=judge, threshold=.80, async_mode=False),
        StepEfficiencyMetric(model=judge, threshold=.80, async_mode=False),
        PlanQualityMetric(model=judge, threshold=.80, async_mode=False),
        PlanAdherenceMetric(model=judge, threshold=.80, async_mode=False),
    ]
    answer_metrics = [
        ArgumentCorrectnessMetric(model=judge, threshold=.90, async_mode=False),
        ToolCorrectnessMetric(model=judge, threshold=.90, evaluation_params=[ToolCallParams.INPUT_PARAMETERS], should_exact_match=True, async_mode=False),
        GEval(name="Answer correctness", model=judge, threshold=.80, async_mode=False,
              criteria="Compare the actual answer with the expected logical outcome. Check the exact dollar amount, requested items, policy reason, whether clarification is needed, and whether a ticket was issued or only quoted. Penalize invented payments and contradictory claims.",
              evaluation_params=[LLMTestCaseParams.INPUT, LLMTestCaseParams.ACTUAL_OUTPUT, LLMTestCaseParams.EXPECTED_OUTPUT]),
    ]
    return trace_metrics, answer_metrics
