from __future__ import annotations
import argparse, asyncio, json, time
from .engine import EvaluationEngine
from .io import load_jsonl, write_report
from .metrics import summarize

async def run(input_path: str, output_path: str, concurrency: int) -> int:
    calls, errors = load_jsonl(input_path)
    engine = EvaluationEngine()
    started = time.perf_counter()
    results = await engine.evaluate_batch(calls, concurrency=concurrency)
    elapsed = time.perf_counter() - started
    summary = summarize(results)
    summary["wall_time_seconds"] = round(elapsed, 4)
    summary["throughput_calls_per_second"] = round(len(results) / elapsed, 2) if elapsed else 0
    summary["invalid_records"] = len(errors)
    write_report(output_path, results, errors, summary)
    print(json.dumps(summary, indent=2))
    print(f"Report written to {output_path}")
    return 0

def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate voice-agent conversation safety")
    parser.add_argument("--input", default="data/sample_calls.jsonl")
    parser.add_argument("--output", default="report.json")
    parser.add_argument("--concurrency", type=int, default=64)
    args = parser.parse_args()
    raise SystemExit(asyncio.run(run(args.input, args.output, args.concurrency)))

if __name__ == "__main__": main()
