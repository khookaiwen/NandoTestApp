"""Scoring and zone generation logic for the Nando's Flame Grill game."""

from decimal import Decimal, ROUND_HALF_UP
import random
from typing import Dict, List, Optional


def round2(value: float) -> float:
    """Round a float to 2 decimal places using standard half-up rounding."""
    return float(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def generate_perfect_centers(rounds: int = 3) -> List[float]:
    """Generate secret Perfect_Center timestamps in [4.00, 8.50] rounded to 2dp."""
    return [round(random.randint(400, 850) / 100.0, 2) for _ in range(rounds)]


def score_tap(perfect_center: float, tap_time: Optional[float]) -> Dict:
    """Grade a single player's tap against the round's Perfect_Center.

    Uses integer centiseconds after rounding tap_time to 2 decimal places so
    boundary checks match the continuous golf-scoring specification exactly.
    """
    if tap_time is None:
        return {
            "stage": "BURNT",
            "displayed_score": 5.00,
            "raw_deviation": 10.00,
            "tap_time": None,
            "timed_out": True,
        }

    rounded_tap = round2(float(tap_time))
    c_cs = int(round(round2(float(perfect_center)) * 100))
    tap_cs = int(round(rounded_tap * 100))

    signed_cs = tap_cs - c_cs
    diff_cs = abs(signed_cs)
    raw_dev = round(diff_cs / 100.0, 2)

    if signed_cs < -100:
        stage = "RAW"
        displayed_score = 5.00
    elif -100 <= signed_cs < -50:
        stage = "UNDER"
        displayed_score = raw_dev
    elif -50 <= signed_cs <= 50:
        stage = "PERFECT"
        displayed_score = 0.00
    elif 50 < signed_cs <= 100:
        stage = "OVER"
        displayed_score = raw_dev
    else:
        stage = "BURNT"
        displayed_score = 5.00

    return {
        "stage": stage,
        "displayed_score": round2(displayed_score),
        "raw_deviation": round2(raw_dev),
        "tap_time": rounded_tap,
        "timed_out": False,
    }


def compute_podium_and_group_score(
    players: List[Dict], round_results: List[Dict]
) -> Dict:
    """Aggregate 3-round scores for all players and compute the group average."""
    if not players:
        return {
            "podium": [],
            "group_score": 0.00,
            "group_raw_deviation": 0.00,
            "player_count": 0,
        }

    totals: Dict[str, Dict] = {}
    for player in players:
        pid = player["id"]
        totals[pid] = {
            "player_id": pid,
            "nickname": player["nickname"],
            "is_host": bool(player.get("is_host", False)),
            "total_score": 0.00,
            "total_raw_deviation": 0.00,
            "perfect_count": 0,
            "stages": [],
        }

    for rnd in round_results:
        for res in rnd.get("results", []):
            pid = res["player_id"]
            if pid not in totals:
                continue
            entry = totals[pid]
            entry["total_score"] = round2(entry["total_score"] + res["displayed_score"])
            entry["total_raw_deviation"] = round2(
                entry["total_raw_deviation"] + res["raw_deviation"]
            )
            if res["stage"] == "PERFECT":
                entry["perfect_count"] += 1
            entry["stages"].append(res["stage"])

    podium = sorted(
        totals.values(),
        key=lambda p: (p["total_score"], p["total_raw_deviation"], p["nickname"].lower()),
    )
    for idx, entry in enumerate(podium, start=1):
        entry["rank"] = idx

    count = len(podium)
    group_score = round2(sum(p["total_score"] for p in podium) / count)
    group_raw_deviation = round2(sum(p["total_raw_deviation"] for p in podium) / count)

    return {
        "podium": podium,
        "group_score": group_score,
        "group_raw_deviation": group_raw_deviation,
        "player_count": count,
    }
