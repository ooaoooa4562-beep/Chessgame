"""Small sequential loopback benchmark on a fresh disposable database."""

import math
import re
from statistics import median
from time import perf_counter

import httpx
from .session import server

with server() as (url, _), httpx.Client(base_url=url, trust_env=False) as client:
    page = client.get("/").raise_for_status()
    client.headers["X-CSRFToken"] = re.search('data-csrf="([^"]+)"', page.text)[1]
    client.post("/api/auth", json={}).raise_for_status()
    times = []
    for i in range(6):
        room = (
            client.post("/api/new", json={"mode": "local", "seconds": 0})
            .raise_for_status()
            .json()
        )
        for ply, uci in enumerate(
            "e2e4 e7e5 g1f3 b8c6 f1b5 a7a6 b5a4 g8f6 e1g1 f8e7".split()
        ):
            start = perf_counter()
            response = client.post(
                f"/api/room/{room['id']}/move", json={"ply": ply, "move": uci}
            )
            elapsed = (perf_counter() - start) * 1000
            assert response.raise_for_status().json()["last"] == uci
            if i:
                times.append(elapsed)
    print(
        "POST move, warm loopback, ms",
        len(times),
        "p50",
        round(median(times), 2),
        "p95",
        round(sorted(times)[math.ceil(0.95 * len(times)) - 1], 2),
    )
