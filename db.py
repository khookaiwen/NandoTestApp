"""SQLite persistence for per-restaurant Nando's Flame Grill leaderboards."""

from datetime import datetime, timezone
import sqlite3
import threading
from typing import Dict, List, Optional

RESTAURANTS = [
    "Nando's Soho",
    "Nando's Covent Garden",
    "Nando's Orchard",
    "Nando's Bugis Junction",
]

_SEED_DATA = {
    "Nando's Soho": [
        ("Extra Hot Squad", 0.68, 0.92, 4, "ND-4810"),
        ("PERi Legends", 1.24, 1.56, 2, "ND-4802"),
        ("Garlic & Herb Crew", 2.85, 3.10, 3, "ND-4791"),
        ("Lemon & Herb Solo", 5.15, 5.95, 1, "ND-4775"),
    ],
    "Nando's Covent Garden": [
        ("Wing Command", 0.54, 0.88, 3, "ND-6120"),
        ("Flame Masters", 1.72, 2.04, 4, "ND-6108"),
        ("Table 12 Grillers", 3.40, 3.70, 2, "ND-6095"),
        ("Mild Sauce Mafia", 5.80, 6.40, 5, "ND-6081"),
    ],
    "Nando's Orchard": [
        ("Butterfly Breasties", 0.45, 0.74, 2, "ND-9034"),
        ("PERi Tamerz", 1.48, 1.85, 4, "ND-9019"),
        ("Hot Honey Gang", 2.95, 3.40, 3, "ND-9004"),
        ("Halloumi Heroes", 5.42, 6.12, 2, "ND-8990"),
    ],
    "Nando's Bugis Junction": [
        ("Chilli Charros", 0.77, 1.08, 3, "ND-3312"),
        ("Cheeky Nando's", 1.65, 1.95, 5, "ND-3301"),
        ("Smoky Thighs", 3.18, 3.60, 2, "ND-3288"),
        ("Solo Rooster", 5.55, 6.30, 1, "ND-3274"),
    ],
}


class LeaderboardDB:
    """Thread-safe SQLite store for per-restaurant leaderboard rankings."""

    def __init__(self, db_path: str = "leaderboard.db") -> None:
        self.db_path = db_path
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS leaderboard (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    restaurant TEXT NOT NULL,
                    group_name TEXT NOT NULL,
                    group_score REAL NOT NULL,
                    group_raw_deviation REAL NOT NULL,
                    player_count INTEGER NOT NULL,
                    order_ref TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_leaderboard_restaurant_rank
                ON leaderboard (restaurant, group_score ASC, group_raw_deviation ASC, id ASC)
                """
            )
            self._conn.commit()

    def seed_if_empty(self) -> None:
        """Populate initial mock teams per restaurant if the table has no rows."""
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) AS cnt FROM leaderboard").fetchone()
            if row and row["cnt"] > 0:
                return
            now = datetime.now(timezone.utc).isoformat()
            rows = []
            for restaurant, entries in _SEED_DATA.items():
                for group_name, score, raw_dev, pcount, order_ref in entries:
                    rows.append(
                        (restaurant, group_name, score, raw_dev, pcount, order_ref, now)
                    )
            self._conn.executemany(
                """
                INSERT INTO leaderboard (
                    restaurant, group_name, group_score, group_raw_deviation,
                    player_count, order_ref, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
            self._conn.commit()

    def add_entry(
        self,
        restaurant: str,
        group_name: str,
        group_score: float,
        group_raw_deviation: float,
        player_count: int,
        order_ref: Optional[str] = None,
    ) -> Dict:
        """Insert a group result and return its id, 1-based rank, and total count."""
        created_at = datetime.now(timezone.utc).isoformat()
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO leaderboard (
                    restaurant, group_name, group_score, group_raw_deviation,
                    player_count, order_ref, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    restaurant,
                    group_name,
                    float(group_score),
                    float(group_raw_deviation),
                    int(player_count),
                    order_ref,
                    created_at,
                ),
            )
            self._conn.commit()
            entry_id = cur.lastrowid

            ranked = self._conn.execute(
                """
                SELECT id FROM leaderboard
                WHERE restaurant = ?
                ORDER BY group_score ASC, group_raw_deviation ASC, created_at ASC, id ASC
                """,
                (restaurant,),
            ).fetchall()

            rank = 1
            for idx, r in enumerate(ranked, start=1):
                if r["id"] == entry_id:
                    rank = idx
                    break

            return {
                "id": entry_id,
                "rank": rank,
                "total_entries": len(ranked),
            }

    def get_leaderboard(self, restaurant: str, limit: int = 20) -> List[Dict]:
        """Fetch top ranked groups for a specific restaurant."""
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, restaurant, group_name, group_score, group_raw_deviation,
                       player_count, order_ref, created_at
                FROM leaderboard
                WHERE restaurant = ?
                ORDER BY group_score ASC, group_raw_deviation ASC, created_at ASC, id ASC
                LIMIT ?
                """,
                (restaurant, int(limit)),
            ).fetchall()

        return [
            {
                "rank": idx,
                "id": r["id"],
                "restaurant": r["restaurant"],
                "group_name": r["group_name"],
                "group_score": round(r["group_score"], 2),
                "group_raw_deviation": round(r["group_raw_deviation"], 2),
                "player_count": r["player_count"],
                "order_ref": r["order_ref"],
                "created_at": r["created_at"],
            }
            for idx, r in enumerate(rows, start=1)
        ]

    def close(self) -> None:
        with self._lock:
            self._conn.close()
