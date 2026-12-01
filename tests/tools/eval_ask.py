"""Evaluate POST /ask end-to-end RAG answers using only the Python standard library.

Usage:
    python tests/tools/eval_ask.py --base-url http://localhost:8000
"""

import argparse
import json
from pathlib import Path
import sys
import urllib.error
import urllib.request

REFUSAL_ANSWER = "I don't know based on the provided documents."


def _normalize(text: str) -> str:
    return " ".join(text.lower().split())


def _post_ask(base_url: str, question: str) -> dict:
    url = f"{base_url}/ask"
    data = json.dumps({"question": question}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code} from {url}: {body}") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate POST /ask answers.")
    parser.add_argument(
        "--base-url",
        default="http://localhost:8000",
        help="Base URL of the running API (default: http://localhost:8000)",
    )
    parser.add_argument(
        "--eval-file",
        default=str(Path(__file__).resolve().parent.parent / "retrieval_eval.json"),
        help="Path to retrieval_eval.json",
    )
    args = parser.parse_args()

    base_url = args.base_url.rstrip("/")
    eval_data = json.loads(Path(args.eval_file).read_text(encoding="utf-8"))

    ans_pass = 0
    off_refused = 0
    off_total = 0
    near_refused = 0
    near_total = 0
    gen_times: list[float] = []

    print(f"\nEvaluating POST /ask against {base_url}\n")
    print(f"{'ID':<13} {'TYPE':<10} {'RESULT':<6} {'GEN_MS':>9}  ANSWER")
    print("-" * 100)

    for item in eval_data["answerable"]:
        resp = _post_ask(base_url, item["question"])
        answer = resp["answer"]
        gen_ms = resp["timings_ms"]["generation"]
        gen_times.append(gen_ms)

        passed = _normalize(item["expected_phrase"]) in _normalize(answer) and len(resp["sources"]) > 0
        if passed:
            ans_pass += 1

        status = "PASS" if passed else "FAIL"
        ans_short = " ".join(answer.split())[:70]
        print(f"{item['id']:<13} {item['style']:<10} {status:<6} {gen_ms:>9.1f}  {ans_short}")

    for item in eval_data["unanswerable"]:
        resp = _post_ask(base_url, item["question"])
        answer = resp["answer"]
        gen_ms = resp["timings_ms"]["generation"]
        if gen_ms > 0:
            gen_times.append(gen_ms)

        passed = answer.strip() == REFUSAL_ANSWER and resp["sources"] == []
        if item["category"] == "off_topic":
            off_total += 1
            if passed:
                off_refused += 1
        else:
            near_total += 1
            if passed:
                near_refused += 1

        status = "PASS" if passed else "FAIL"
        ans_short = " ".join(answer.split())[:70]
        print(f"{item['id']:<13} {item['category']:<10} {status:<6} {gen_ms:>9.1f}  {ans_short}")

    total_ans = len(eval_data["answerable"])
    print("\n--- Summary ---")
    print(f"Answerable accuracy: {ans_pass}/{total_ans} ({ans_pass/total_ans:.0%})")
    print(f"Off-topic refused:   {off_refused}/{off_total}")
    print(f"Near-miss refused:   {near_refused}/{near_total}")
    if gen_times:
        gen_sorted = sorted(gen_times)
        mid = gen_sorted[len(gen_sorted) // 2]
        print(f"Generation time ms -> median: {mid:.1f}, max: {max(gen_times):.1f}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
