"""Evaluate POST /search retrieval quality using only the Python standard library.

Usage:
    python tests/tools/eval_retrieval.py --base-url http://localhost:8000
"""

import argparse
import json
from pathlib import Path
import sys
import urllib.error
import urllib.request


def _http_json(url: str, payload: dict | None = None) -> dict | list:
    data = None
    headers = {}
    method = "GET"
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
        method = "POST"

    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code} from {url}: {body}") from exc


def load_all_chunk_texts(base_url: str) -> list[str]:
    """Fetch all stored chunks so we can separate chunking issues from retrieval misses."""
    docs = _http_json(f"{base_url}/documents")
    all_texts: list[str] = []
    for doc in docs:
        chunks_resp = _http_json(f"{base_url}/documents/{doc['id']}/chunks")
        for chunk in chunks_resp.get("chunks", []):
            all_texts.append(chunk["text"])
    return all_texts


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate POST /search retrieval.")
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

    all_chunk_texts = load_all_chunk_texts(base_url)
    if not all_chunk_texts:
        print("ERROR: No chunks found in API. Upload sample.pdf and sample_long.pdf first.")
        return 1

    hit_at_1 = 0
    hit_at_3 = 0
    chunking_issues = 0
    answerable_scores: list[float] = []
    unanswerable_top_scores: list[float] = []

    print(f"\nEvaluating against {base_url} ({len(all_chunk_texts)} total chunks)\n")
    header = f"{'ID':<13} {'TYPE':<10} {'STATUS':<15} {'SCORE':>7}  QUESTION"
    print(header)
    print("-" * len(header) + "-" * 40)

    for item in eval_data["answerable"]:
        phrase = item["expected_phrase"].lower()
        intact_in_chunk = any(phrase in chunk.lower() for chunk in all_chunk_texts)

        resp = _http_json(
            f"{base_url}/search",
            payload={"question": item["question"], "top_k": 3},
        )
        results = resp.get("results", [])

        matched_rank = None
        matched_score = None
        for idx, hit in enumerate(results, start=1):
            if phrase in hit["text"].lower():
                matched_rank = idx
                matched_score = hit["score"]
                break

        if not intact_in_chunk:
            status = "CHUNKING"
            chunking_issues += 1
            score_str = f"{results[0]['score']:.4f}" if results else "  N/A "
        elif matched_rank == 1:
            status = "HIT@1"
            hit_at_1 += 1
            hit_at_3 += 1
            answerable_scores.append(matched_score)
            score_str = f"{matched_score:.4f}"
        elif matched_rank is not None:
            status = f"HIT@{matched_rank}"
            hit_at_3 += 1
            answerable_scores.append(matched_score)
            score_str = f"{matched_score:.4f}"
        else:
            status = "RETRIEVAL_MISS"
            score_str = f"{results[0]['score']:.4f}" if results else "  N/A "

        q_short = item["question"][:60] + ("..." if len(item["question"]) > 60 else "")
        print(f"{item['id']:<13} {item['style']:<10} {status:<15} {score_str:>7}  {q_short}")

    for item in eval_data["unanswerable"]:
        resp = _http_json(
            f"{base_url}/search",
            payload={"question": item["question"], "top_k": 3},
        )
        results = resp.get("results", [])
        top_score = results[0]["score"] if results else 0.0
        unanswerable_top_scores.append(top_score)

        q_short = item["question"][:60] + ("..." if len(item["question"]) > 60 else "")
        print(f"{item['id']:<13} {item['category']:<10} {'UNANS_TOP1':<15} {top_score:>7.4f}  {q_short}")

    total_ans = len(eval_data["answerable"])
    print("\n--- Summary ---")
    print(f"Answerable: {total_ans} | Hit@1: {hit_at_1}/{total_ans} ({hit_at_1/total_ans:.0%}) | Hit@3: {hit_at_3}/{total_ans} ({hit_at_3/total_ans:.0%})")
    print(f"Chunking issues (fact split across chunks): {chunking_issues}")
    if answerable_scores:
        print(
            f"Answerable matched scores -> min: {min(answerable_scores):.4f}, "
            f"avg: {sum(answerable_scores)/len(answerable_scores):.4f}, "
            f"max: {max(answerable_scores):.4f}"
        )
    if unanswerable_top_scores:
        print(
            f"Unanswerable top-1 scores -> min: {min(unanswerable_top_scores):.4f}, "
            f"avg: {sum(unanswerable_top_scores)/len(unanswerable_top_scores):.4f}, "
            f"max: {max(unanswerable_top_scores):.4f}"
        )

    if answerable_scores and unanswerable_top_scores:
        min_ans = min(answerable_scores)
        max_unans = max(unanswerable_top_scores)
        if min_ans > max_unans:
            midpoint = (min_ans + max_unans) / 2
            print(f"Clean separation! Suggested SEARCH_MIN_SCORE: {midpoint:.2f} (gap: {max_unans:.4f} < {min_ans:.4f})")
        else:
            print(
                f"Overlap between answerable min ({min_ans:.4f}) and unanswerable max ({max_unans:.4f}); "
                "a hard SEARCH_MIN_SCORE threshold would either drop valid hits or pass near-misses."
            )

    return 0


if __name__ == "__main__":
    sys.exit(main())
