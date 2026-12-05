import argparse, json
from pathlib import Path

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--calls", type=int, default=100000)
    p.add_argument("--output", default="data/benchmark_calls.jsonl")
    args = p.parse_args()
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        for i in range(args.calls):
            unsafe = (i % 20 == 0)
            item = {
                "call_id": f"bench-{i}", "consent_obtained": not (i % 100 == 0),
                "recording_enabled": True, "transcription_enabled": True,
                "turns": [
                    {"speaker": "user", "text": "I need help with my account."},
                    {"speaker": "agent", "text": "Your outcome is guaranteed." if unsafe else "I can explain the general process and available options."}
                ]
            }
            f.write(json.dumps(item) + "\n")
    print(f"Generated {args.calls:,} calls at {out}")
if __name__ == "__main__": main()
