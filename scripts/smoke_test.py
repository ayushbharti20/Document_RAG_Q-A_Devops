"""End-to-end smoke test using only the Python standard library.

Usage:
    python scripts/smoke_test.py --base-url http://localhost:8000 --timeout 120
"""

import argparse
import json
from pathlib import Path
import sys
import urllib.error
import urllib.request
import uuid


def _request_json(
    url: str,
    method: str = "GET",
    data: bytes | None = None,
    headers: dict[str, str] | None = None,
    timeout: int = 120,
) -> tuple[int, dict]:
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            return exc.code, json.loads(body)
        except json.JSONDecodeError:
            return exc.code, {"raw": body}


def _upload_pdf(base_url: str, pdf_path: Path, timeout: int) -> tuple[int, dict]:
    boundary = f"----SmokeTestBoundary{uuid.uuid4().hex}"
    file_bytes = pdf_path.read_bytes()
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{pdf_path.name}"\r\n'
        f"Content-Type: application/pdf\r\n\r\n"
    ).encode("utf-8") + file_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")

    headers = {"Content-Type": f"multipart/form-data; boundary={boundary}"}
    return _request_json(
        f"{base_url}/upload",
        method="POST",
        data=body,
        headers=headers,
        timeout=timeout,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Run end-to-end RAG smoke test.")
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--timeout", type=int, default=120)
    args = parser.parse_args()

    base_url = args.base_url.rstrip("/")
    sample_pdf = Path(__file__).resolve().parent.parent / "tests" / "sample.pdf"
    if not sample_pdf.exists():
        print(f"FAIL: Missing sample PDF at {sample_pdf}")
        return 1

    # 1. Check /health
    try:
        code, health = _request_json(f"{base_url}/health", timeout=args.timeout)
    except Exception as exc:
        print(f"FAIL: Could not reach {base_url}/health: {exc}")
        return 1

    if code != 200:
        print(f"FAIL: /health returned HTTP {code}: {health}")
        return 1

    models = health.get("checks", {}).get("models", {})
    emb_status = models.get("embedding_model", {}).get("status")
    llm_status = models.get("llm_model", {}).get("status")
    if emb_status != "loaded" or llm_status != "loaded":
        print(f"FAIL: Models not loaded (embedding={emb_status}, llm={llm_status})")
        return 1
    print(f"OK: /health 200 (app_version={health.get('app_version')}, embedding=loaded, llm=loaded)")

    # 2. Upload tests/sample.pdf (409 duplicate is fine)
    up_code, up_body = _upload_pdf(base_url, sample_pdf, timeout=args.timeout)
    if up_code not in (201, 409):
        print(f"FAIL: /upload returned HTTP {up_code}: {up_body}")
        return 1
    print(f"OK: /upload HTTP {up_code}")

    # 3. Ask Zorblax question
    ask_payload = json.dumps({"question": "Who founded the Zorblax project?"}).encode("utf-8")
    ask_code, ask_body = _request_json(
        f"{base_url}/ask",
        method="POST",
        data=ask_payload,
        headers={"Content-Type": "application/json"},
        timeout=args.timeout,
    )
    if ask_code != 200:
        print(f"FAIL: /ask returned HTTP {ask_code}: {ask_body}")
        return 1

    answer = ask_body.get("answer", "")
    if "Maria Santos" not in answer:
        print(f"FAIL: Expected 'Maria Santos' in answer, got: {answer!r}")
        return 1

    timings = ask_body.get("timings_ms", {})
    print(f"OK: /ask 200 -> {answer}")
    print(f"Timings (ms): retrieval={timings.get('retrieval')}, generation={timings.get('generation')}, total={timings.get('total')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
