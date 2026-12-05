"""Print the native engine's intent accuracy on the held-out set, per intent, with misses.

uv run python scripts/eval_intents.py
"""

from pathlib import Path

from forge_app.assistant.engine import build_engine
from forge_app.assistant.evaluation import evaluate, load

EVAL_SET = Path(__file__).resolve().parents[1] / "tests" / "eval" / "intents.jsonl"

if __name__ == "__main__":
    print(evaluate(build_engine(), load(EVAL_SET)).summary())
