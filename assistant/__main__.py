"""Ask a question from the terminal, to try the chat without Streamlit:

    python -m assistant "Cosa è successo al petrolio questa settimana?"

Prints how the model read the question, the facts it was given and the
checked answer, with timings.
"""

import argparse
import sys
import time
from datetime import datetime, timezone

from assistant import core
from dashboard import data, metrics


def main() -> int:
    parser = argparse.ArgumentParser(description="Ask a question about the annotated news.")
    parser.add_argument("question")
    args = parser.parse_args()

    loaded = data.load_annotations()
    if loaded.warning:
        print(f"WARNING: {loaded.warning}\n")
    runs = metrics.annotation_runs(loaded.frame)
    if runs.empty:
        print("No annotations yet. Run `python run_pipeline.py` first.")
        return 1
    model, schema = runs.at[0, "model_name"], runs.at[0, "schema_version"]
    frame = metrics.select_run(loaded.frame, model, schema)
    today = datetime.now(timezone.utc).date()

    print(f"Data: {loaded.source}, run {model} / {schema}, {len(frame)} articles\n")
    plan = core.plan(args.question, frame, today)
    print(f"QUESTION READ IN {plan.seconds:.1f} s")
    print(plan.intent.model_dump_json(indent=2))
    if not plan.intent_understood:
        print("(the model's answer could not be read: general summary used)")
    print("\nFACTS GIVEN TO THE MODEL")
    print(plan.facts.text())
    print("\nANSWER")
    started = time.perf_counter()
    pieces = []
    for piece in core.stream(plan):
        pieces.append(piece)
        print(piece, end="", flush=True)
    reply = core.finish(plan, "".join(pieces), plan.seconds + time.perf_counter() - started)
    print(f"\n\nANSWER WRITTEN IN {time.perf_counter() - started:.1f} s")
    if reply.replaced:
        print(f"CHECK FAILED, numbers not in the facts: {reply.unsupported}")
        print("SHOWN INSTEAD:")
        print(reply.text)
    else:
        print("CHECK PASSED" if reply.generated else "FIXED TEXT (no model needed)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
