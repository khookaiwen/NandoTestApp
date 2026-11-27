import json
import os
import tempfile
import threading
import time
import unittest
from urllib.parse import quote
from urllib.request import Request, urlopen

from db import RESTAURANTS
from server import GameConfig, create_server


class TestFlameGrillAPI(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "test_leaderboard.db")
        self.config = GameConfig(
            total_rounds=3,
            how_to_play_sec=0.1,
            countdown_sec=0.1,
            round_duration_sec=0.45,
            grace_sec=0.1,
            reveal_auto_sec=5.0,
            max_players=8,
        )
        self.server = create_server(
            host="127.0.0.1", port=0, db_path=self.db_path, config=self.config
        )
        self.port = self.server.server_port
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown_all()
        self.server.db.close()
        self.thread.join(timeout=2.0)
        self.tmpdir.cleanup()

    def _req(self, path, method="GET", body=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"} if body is not None else {}
        req = Request(f"{self.base_url}{path}", data=data, headers=headers, method=method)
        with urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    def _wait_for_phase(self, code, target_phase, timeout=3.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            _, state = self._req(f"/api/rooms/{code}")
            if state["phase"] == target_phase:
                return state
            time.sleep(0.04)
        self.fail(f"Timed out waiting for phase {target_phase}")

    def test_multiplayer_full_flow_and_no_early_leak(self):
        restaurant = RESTAURANTS[0]
        status, created = self._req(
            "/api/rooms",
            method="POST",
            body={
                "restaurant": restaurant,
                "groupName": "Test Smoke Squad",
                "nickname": "HostAlex",
                "orderRef": "ND-1234",
            },
        )
        self.assertEqual(status, 201)
        code = created["roomCode"]
        host_id = created["playerId"]
        self.assertNotIn("perfect_centers", created["state"])
        self.assertEqual(created["state"]["phase"], "LOBBY")

        _, joined = self._req(
            f"/api/rooms/{code}/join",
            method="POST",
            body={"nickname": "FriendSam"},
        )
        friend_id = joined["playerId"]
        self.assertEqual(len(joined["state"]["players"]), 2)

        _, started = self._req(
            f"/api/rooms/{code}/start",
            method="POST",
            body={"playerId": host_id},
        )
        self.assertEqual(started["state"]["phase"], "HOW_TO_PLAY")
        self.assertNotIn("perfect_centers", started["state"])

        for rnd in range(3):
            active = self._wait_for_phase(code, "ACTIVE_GRILL")
            self.assertEqual(active["current_round"], rnd)
            self.assertNotIn("perfect_centers", active)
            self.assertEqual(len(active["completed_rounds"]), rnd)

            # Host taps every round; Friend taps Rounds 0 and 1 and goes AFK in Round 2.
            self._req(
                f"/api/rooms/{code}/tap",
                method="POST",
                body={"playerId": host_id, "roundIndex": rnd, "tapTime": 0.25},
            )
            if rnd < 2:
                _, after_both = self._req(
                    f"/api/rooms/{code}/tap",
                    method="POST",
                    body={"playerId": friend_id, "roundIndex": rnd, "tapTime": 0.30},
                )
                # Reveal MUST stay locked even when all players have tapped!
                self.assertEqual(after_both["state"]["phase"], "ACTIVE_GRILL")

            reveal = self._wait_for_phase(code, "ROUND_REVEAL")
            self.assertEqual(len(reveal["completed_rounds"]), rnd + 1)
            latest = reveal["completed_rounds"][-1]
            self.assertIn("perfect_center", latest)
            self.assertEqual(len(latest["results"]), 2)

            if rnd == 2:
                friend_res = [r for r in latest["results"] if r["player_id"] == friend_id][0]
                self.assertTrue(friend_res["timed_out"])
                self.assertEqual(friend_res["raw_deviation"], 10.00)

            _, advanced = self._req(
                f"/api/rooms/{code}/advance",
                method="POST",
                body={"playerId": host_id},
            )
            expected_next = "COUNTDOWN" if rnd < 2 else "FINAL_PODIUM"
            self.assertEqual(advanced["state"]["phase"], expected_next)

        _, final_state = self._req(f"/api/rooms/{code}")
        self.assertEqual(final_state["phase"], "FINAL_PODIUM")
        self.assertIsNotNone(final_state["final_summary"])
        self.assertIsNotNone(final_state["leaderboard_entry"])

        _, lb = self._req(f"/api/leaderboard?restaurant={quote(restaurant)}")
        matching = [e for e in lb["entries"] if e["group_name"] == "Test Smoke Squad"]
        self.assertEqual(len(matching), 1)
        self.assertEqual(matching[0]["player_count"], 2)

    def test_solo_flow_reaches_podium_and_leaderboard(self):
        restaurant = RESTAURANTS[1]
        _, created = self._req(
            "/api/rooms",
            method="POST",
            body={
                "restaurant": restaurant,
                "groupName": "Solo Griller",
                "nickname": "SoloPlayer",
                "orderRef": "ND-7777",
            },
        )
        code = created["roomCode"]
        host_id = created["playerId"]
        self._req(f"/api/rooms/{code}/start", method="POST", body={"playerId": host_id})

        for rnd in range(3):
            self._wait_for_phase(code, "ACTIVE_GRILL")
            self._req(
                f"/api/rooms/{code}/tap",
                method="POST",
                body={"playerId": host_id, "roundIndex": rnd, "tapTime": 0.20},
            )
            self._wait_for_phase(code, "ROUND_REVEAL")
            self._req(f"/api/rooms/{code}/advance", method="POST", body={"playerId": host_id})

        _, final_state = self._req(f"/api/rooms/{code}")
        self.assertEqual(final_state["phase"], "FINAL_PODIUM")
        self.assertEqual(final_state["final_summary"]["player_count"], 1)

        _, lb = self._req(f"/api/leaderboard?restaurant={quote(restaurant)}")
        self.assertTrue(any(e["group_name"] == "Solo Griller" for e in lb["entries"]))

    def test_health_endpoint(self):
        status, body = self._req("/health")
        self.assertEqual(status, 200)
        self.assertEqual(body, {"status": "ok"})


if __name__ == "__main__":
    unittest.main()
