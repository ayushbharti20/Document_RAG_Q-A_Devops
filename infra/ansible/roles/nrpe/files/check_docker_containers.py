#!/usr/bin/env python3
"""Nagios plugin: Docker Compose container status (stdlib only).
Takes no arguments, so it is safe to allow through sudo."""
import subprocess
import sys

PROJECT = "rag-app"
EXPECTED = ["api", "postgres", "qdrant"]


def main():
    try:
        out = subprocess.run(
            ["/usr/bin/docker", "ps", "-a",
             "--filter", f"label=com.docker.compose.project={PROJECT}",
             "--format", '{{.Label "com.docker.compose.service"}}|{{.Status}}'],
            capture_output=True, text=True, timeout=20, check=True).stdout
    except Exception as exc:
        print(f"DOCKER UNKNOWN - cannot query docker: {exc}")
        return 3
    status = {}
    for line in out.splitlines():
        if "|" in line:
            name, st = line.split("|", 1)
            status[name] = st
    bad, starting, healthy = [], [], 0
    for svc in EXPECTED:
        st = status.get(svc)
        if st is None:
            bad.append(f"{svc} missing")
        elif not st.startswith("Up") or "unhealthy" in st:
            bad.append(f"{svc}: {st}")
        elif "health: starting" in st:
            starting.append(f"{svc} starting")
        else:
            healthy += 1
    perf = f"| healthy={healthy};;;0;{len(EXPECTED)}"
    if bad:
        print(f"DOCKER CRITICAL - {'; '.join(bad)} {perf}")
        return 2
    if starting:
        print(f"DOCKER WARNING - {'; '.join(starting)} {perf}")
        return 1
    print(f"DOCKER OK - {healthy}/{len(EXPECTED)} containers up and healthy {perf}")
    return 0


sys.exit(main())
