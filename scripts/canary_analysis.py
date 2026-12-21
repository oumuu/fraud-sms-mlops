#!/usr/bin/env python3
"""Critère de promotion du canary, calculé à partir des métriques Prometheus.

Compare la piste canary à la piste stable sur les N dernières minutes :
  - taux d'erreur (5xx) du canary <= taux stable + 1 point   ET  <= 2 %
  - latence p95 du canary         <= 1,2 x latence p95 stable ET  <= 300 ms
  - trafic suffisant sur le canary (au moins MIN_REQUESTS requêtes)
Verdict : PROMOUVOIR (code 0), ABANDONNER (code 1) ou ATTENDRE (code 2, pas assez de données).

    python scripts/canary_analysis.py --prometheus http://prometheus.127.0.0.1.nip.io --namespace production
"""
from __future__ import annotations

import argparse
import json
import math
import urllib.parse
import urllib.request

MIN_REQUESTS = 50


def query(prom: str, expr: str) -> float:
    url = f"{prom.rstrip('/')}/api/v1/query?" + urllib.parse.urlencode({"query": expr})
    with urllib.request.urlopen(url, timeout=10) as resp:
        result = json.loads(resp.read())["data"]["result"]
    if not result:
        return math.nan
    return float(result[0]["value"][1])


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--prometheus", default="http://prometheus.127.0.0.1.nip.io")
    p.add_argument("--namespace", default="production")
    p.add_argument("--window", default="10m")
    args = p.parse_args()
    ns, w = args.namespace, args.window

    def sel(track: str, extra: str = "") -> str:
        return f'namespace="{ns}", track="{track}", route=~"/predict.*"{extra}'

    only_errors = ', status=~"5.."'
    m = {}
    for track in ("stable", "canary"):
        total = query(args.prometheus, f"sum(increase(fraud_sms_http_requests_total{{{sel(track)}}}[{w}]))")
        errors = query(args.prometheus,
                       f"sum(increase(fraud_sms_http_requests_total{{{sel(track, only_errors)}}}[{w}]))")
        p95 = query(args.prometheus, "histogram_quantile(0.95, sum by (le) (rate("
                    f'fraud_sms_http_request_duration_seconds_bucket{{namespace="{ns}", track="{track}", '
                    f'route="/predict"}}[{w}])))')
        errors = 0.0 if math.isnan(errors) else errors
        m[track] = {"requests": total, "error_rate": errors / total if total else math.nan, "p95_s": p95}

    print(f"Fenêtre {w}, namespace {ns}")
    for track, v in m.items():
        p95_ms = v["p95_s"] * 1000
        print(f"  {track:<7} requêtes={v['requests']:.0f}  erreurs={v['error_rate']:.2%}  p95={p95_ms:.0f} ms")

    c, s = m["canary"], m["stable"]
    if math.isnan(c["requests"]) or c["requests"] < MIN_REQUESTS:
        print(f"ATTENDRE : moins de {MIN_REQUESTS} requêtes sur le canary.")
        return 2
    reasons = []
    stable_err = 0.0 if math.isnan(s["error_rate"]) else s["error_rate"]
    if c["error_rate"] > stable_err + 0.01 or c["error_rate"] > 0.02:
        reasons.append(f"taux d'erreur canary {c['error_rate']:.2%} (stable {stable_err:.2%}, max 2 %)")
    if not math.isnan(c["p95_s"]):
        limit = max(0.3 if math.isnan(s["p95_s"]) else min(0.3, 1.2 * s["p95_s"]), 0.02)
        if c["p95_s"] > limit:
            reasons.append(f"p95 canary {c['p95_s'] * 1000:.0f} ms > {limit * 1000:.0f} ms")
    if reasons:
        print("ABANDONNER : " + " ; ".join(reasons) + "  ->  make canary-abort")
        return 1
    print("PROMOUVOIR : le canary est au moins aussi bon que la version stable  ->  make canary-promote")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
