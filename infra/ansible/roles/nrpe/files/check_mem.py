#!/usr/bin/env python3
"""Nagios plugin: available memory (stdlib only). Usage: check_mem.py WARN_PCT CRIT_PCT"""
import sys


def main():
    try:
        warn, crit = float(sys.argv[1]), float(sys.argv[2])
        info = {}
        with open("/proc/meminfo") as f:
            for line in f:
                key, value = line.split(":", 1)
                info[key] = int(value.split()[0])  # kB
        total, avail = info["MemTotal"], info["MemAvailable"]
    except Exception as exc:
        print(f"MEMORY UNKNOWN - {exc}")
        return 3
    pct = avail * 100.0 / total
    if pct < crit:
        state, code = "CRITICAL", 2
    elif pct < warn:
        state, code = "WARNING", 1
    else:
        state, code = "OK", 0
    print(f"MEMORY {state} - {pct:.1f}% available ({avail // 1024} of {total // 1024} MiB)"
          f" | available_pct={pct:.1f}%;{warn:g};{crit:g};0;100"
          f" available_mb={avail // 1024}MB;;;0;{total // 1024}")
    return code


sys.exit(main())
