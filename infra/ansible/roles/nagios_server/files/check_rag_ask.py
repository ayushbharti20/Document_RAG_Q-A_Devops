#!/usr/bin/env python3
"""Nagios plugin: end-to-end check of the RAG /ask endpoint (standard library only).

Asks a known question and checks that the reply is valid JSON in the expected
format, is not empty, is not the "I don't know" refusal, contains the expected
text, and arrives fast enough.
Exit codes: 0 OK, 1 WARNING, 2 CRITICAL, 3 UNKNOWN.
"""
import argparse
import json
import sys
import time
import urllib.error
import urllib.request

NAMES = {0: "OK", 1: "WARNING", 2: "CRITICAL", 3: "UNKNOWN"}
REFUSAL_PREFIX = "i don't know"
QUESTION_FIELD = "question"  # JSON field name expected by POST /ask


def finish(code, message, perf=""):
    line = f"AI ANSWER {NAMES[code]} - {message}"
    if perf:
        line += f" | {perf}"
    print(line)
    sys.exit(code)


def parse_args():
    parser = argparse.ArgumentParser(description="Check the RAG /ask endpoint")
    # argparse exits with 2 on bad arguments, which Nagios reads as CRITICAL.
    parser.error = lambda msg: finish(3, f"bad arguments: {msg}")
    parser.add_argument("--url", required=True, help="base URL, e.g. http://172.31.46.55:8000")
    parser.add_argument("--question", default="Who founded the Zorblax project?")
    parser.add_argument("--expect", default="Maria Santos", help="text the answer must contain")
    parser.add_argument("-w", "--warn", type=float, default=25.0, help="warning threshold (seconds)")
    parser.add_argument("-c", "--crit", type=float, default=45.0, help="critical threshold (seconds)")
    parser.add_argument("-t", "--timeout", type=float, default=50.0, help="request timeout (seconds)")
    args = parser.parse_args()
    if not 0 < args.warn < args.crit:
        finish(3, "bad arguments: need 0 < warn < crit")
    if args.timeout <= 0:
        finish(3, "bad arguments: timeout must be positive")
    return args


def perf_string(args, elapsed, data=None):
    parts = [f"response_time={elapsed:.3f}s;{args.warn:g};{args.crit:g};0;{args.timeout:g}"]
    if isinstance(data, dict):
        timings = data.get("timings_ms")
        if isinstance(timings, dict):
            for key in ("retrieval", "generation"):
                value = timings.get(key)
                if isinstance(value, (int, float)):
                    parts.append(f"{key}_ms={value:.0f}ms;;;0")
        sources = data.get("sources")
        if isinstance(sources, list):
            parts.append(f"sources={len(sources)};;;0")
    return " ".join(parts)


def main():
    args = parse_args()
    url = args.url.rstrip("/") + "/ask"
    payload = json.dumps({QUESTION_FIELD: args.question}).encode("utf-8")
    request = urllib.request.Request(
        url, data=payload, method="POST", headers={"Content-Type": "application/json"})
    start = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=args.timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as err:
        perf = perf_string(args, time.monotonic() - start)
        detail = err.read().decode("utf-8", "replace").strip()[:100]
        if err.code == 503 and "queue is full" in detail.lower():
            finish(1, f"app is busy (HTTP 503, LLM queue full), not broken: {detail}", perf)
        if err.code >= 500:
            finish(2, f"HTTP {err.code} from /ask: {detail}", perf)
        finish(3, f"HTTP {err.code} from /ask (check the plugin request): {detail}", perf)
    except OSError as err:  # connection refused, DNS failure, timeout ...
        perf = perf_string(args, time.monotonic() - start)
        finish(2, f"no valid response (connection failed or no reply within {args.timeout:g}s): {err}", perf)

    elapsed = time.monotonic() - start
    try:
        data = json.loads(raw)
    except ValueError:
        finish(2, "response is not valid JSON", perf_string(args, elapsed))
    perf = perf_string(args, elapsed, data)
    if (not isinstance(data, dict) or not isinstance(data.get("answer"), str)
            or not isinstance(data.get("sources"), list)
            or not isinstance(data.get("timings_ms"), dict)):
        finish(2, "response format invalid (need answer, sources, timings_ms)", perf)

    answer = data["answer"].strip()
    shown = answer if len(answer) <= 70 else answer[:67] + "..."
    if not answer:
        finish(2, "answer is empty", perf)
    if answer.lower().startswith(REFUSAL_PREFIX):
        finish(2, f"app refused to answer (is the document missing?): '{shown}'", perf)
    if args.expect.lower() not in answer.lower():
        finish(2, f"answer does not contain '{args.expect}': '{shown}'", perf)
    if elapsed >= args.crit:
        finish(2, f"answer correct but too slow: {elapsed:.1f}s (critical at {args.crit:g}s)", perf)
    if elapsed >= args.warn:
        finish(1, f"answer correct but slow: {elapsed:.1f}s (warning at {args.warn:g}s)", perf)
    finish(0, f"answered in {elapsed:.1f}s and contains '{args.expect}'", perf)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # anything unexpected is a plugin problem, not an app problem
        finish(3, f"plugin error: {exc}")
