#!/usr/bin/env python3
"""Générateur de charge sans dépendance (bibliothèque standard uniquement).

Sert de PREUVE pendant les démonstrations : il compte chaque réponse (200, 5xx, erreurs
réseau), mesure la latence et indique quelle version/piste a répondu.

    python scripts/loadgen.py --url http://localhost:8000 --duration 120 --concurrency 8
    python scripts/loadgen.py --url http://fraud-sms.127.0.0.1.nip.io --duration 300 --rps 40

Code retour 1 si au moins une requête a échoué (utile pour prouver « zéro erreur »).
"""
from __future__ import annotations

import argparse
import collections
import json
import random
import statistics
import threading
import time
import urllib.error
import urllib.request

MESSAGES = [
    "Félicitations ! Votre numéro a gagné 500 000 FCFA. Envoyez 5000 F de frais pour recevoir vos gains",
    "URGENT : votre compte Mobile Money sera suspendu, confirmez votre code secret",
    "Salut, on se retrouve à 18h devant le marché ?",
    "Maman, je suis bien arrivé, je t'appelle ce soir",
    "WINNER!! You have been selected to receive a £900 prize reward. Call now",
    "La réunion de demain est reportée à 10h",
    "Votre colis est bloqué, payez 3500 F de frais de livraison via ce lien",
    "Merci pour hier, c'était une belle soirée",
]


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--url", default="http://localhost:8000")
    p.add_argument("--duration", type=float, default=60, help="secondes")
    p.add_argument("--concurrency", type=int, default=8)
    p.add_argument("--rps", type=float, default=0, help="débit cible total (0 = maximum)")
    p.add_argument("--host-header", default="", help="en-tête Host (accès par IP à un Ingress)")
    p.add_argument("--report-every", type=float, default=10)
    args = p.parse_args()

    endpoint = args.url.rstrip("/") + "/predict"
    lock = threading.Lock()
    status = collections.Counter()
    versions = collections.Counter()
    latencies: list[float] = []
    stop_at = time.time() + args.duration
    delay = args.concurrency / args.rps if args.rps else 0

    def worker():
        while time.time() < stop_at:
            body = json.dumps({"text": random.choice(MESSAGES)}).encode()
            req = urllib.request.Request(endpoint, data=body, headers={"Content-Type": "application/json"})
            if args.host_header:
                req.add_header("Host", args.host_header)
            t0 = time.perf_counter()
            try:
                with urllib.request.urlopen(req, timeout=10) as resp:
                    data = json.loads(resp.read())
                    key = str(resp.status)
                    ver = f"{data.get('track')} / modèle v{data.get('model_version')}"
            except urllib.error.HTTPError as e:
                key, ver = str(e.code), None
            except OSError as e:
                key, ver = f"réseau:{type(e).__name__}", None
            dt = (time.perf_counter() - t0) * 1000
            with lock:
                status[key] += 1
                latencies.append(dt)
                if ver:
                    versions[ver] += 1
            if delay:
                time.sleep(max(0.0, delay - dt / 1000))

    threads = [threading.Thread(target=worker, daemon=True) for _ in range(args.concurrency)]
    start = time.time()
    for t in threads:
        t.start()

    def report(final: bool = False):
        with lock:
            total = sum(status.values())
            ok = status.get("200", 0)
            lat = sorted(latencies)
            p95 = lat[int(len(lat) * 0.95) - 1] if lat else 0
            elapsed = time.time() - start
            head = "RÉSULTAT FINAL" if final else f"[{elapsed:5.0f}s]"
            print(f"{head} requêtes={total} ok={ok} échecs={total - ok} débit={total / elapsed:.1f}/s "
                  f"p50={statistics.median(lat) if lat else 0:.0f}ms p95={p95:.0f}ms", flush=True)
            if final:
                print("  codes :", dict(status))
                print("  réponses par piste/version :", dict(versions))

    while any(t.is_alive() for t in threads):
        time.sleep(min(args.report_every, max(0.1, stop_at - time.time())))
        if time.time() < stop_at:
            report()
    report(final=True)
    return 0 if status and set(status) == {"200"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
