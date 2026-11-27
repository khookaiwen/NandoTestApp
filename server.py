"""Zero-dependency HTTP + SSE server for Nando's Flame Grill Challenge MVP."""

from dataclasses import dataclass, field
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
import queue
import random
import socket
import string
import threading
import time
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import parse_qs, urlparse
import uuid

from db import LeaderboardDB, RESTAURANTS
import scoring


STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")


@dataclass
class GameConfig:
    total_rounds: int = 3
    how_to_play_sec: float = 6.0
    countdown_sec: float = 3.0
    round_duration_sec: float = 10.0
    grace_sec: float = 0.8
    reveal_auto_sec: float = 15.0
    max_players: int = 8


@dataclass
class Player:
    id: str
    nickname: str
    is_host: bool


@dataclass
class Room:
    code: str
    restaurant: str
    group_name: str
    order_ref: str
    host_id: str
    perfect_centers: List[float]
    players: List[Player] = field(default_factory=list)
    phase: str = "LOBBY"
    current_round: int = 0
    phase_started_at: float = field(default_factory=time.monotonic)
    phase_ends_at: Optional[float] = None
    taps: Dict[int, Dict[str, float]] = field(default_factory=dict)
    completed_rounds: List[Dict] = field(default_factory=list)
    final_summary: Optional[Dict] = None
    leaderboard_entry: Optional[Dict] = None
    subscribers: Set[queue.Queue] = field(default_factory=set)
    version: int = 1


def _detect_lan_ip() -> str:
    """Best-effort LAN IP detection for local mobile QR testing."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except OSError:
        return "localhost"
    finally:
        sock.close()


def _generate_room_code(existing: Set[str]) -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    for _ in range(50):
        code = "".join(random.choice(alphabet) for _ in range(5))
        if code not in existing:
            return code
    return uuid.uuid4().hex[:6].upper()


class GameManager:
    """Manages active game rooms, state transitions, and SSE broadcasts."""

    def __init__(self, db: LeaderboardDB, config: Optional[GameConfig] = None) -> None:
        self.db = db
        self.config = config or GameConfig()
        self.lock = threading.RLock()
        self.rooms: Dict[str, Room] = {}
        self._stop_event = threading.Event()
        self._ticker = threading.Thread(target=self._tick_loop, daemon=True)
        self._ticker.start()

    def stop(self) -> None:
        self._stop_event.set()
        with self.lock:
            for room in self.rooms.values():
                for q in list(room.subscribers):
                    try:
                        q.put_nowait(None)
                    except queue.Full:
                        pass
                room.subscribers.clear()
        self._ticker.join(timeout=1.0)

    def _tick_loop(self) -> None:
        while not self._stop_event.wait(0.05):
            now = time.monotonic()
            with self.lock:
                for room in list(self.rooms.values()):
                    self._advance_if_due(room, now)

    def _advance_if_due(self, room: Room, now: float) -> None:
        if room.phase_ends_at is None or now < room.phase_ends_at:
            return

        if room.phase == "HOW_TO_PLAY":
            self._enter_countdown(room, now)
        elif room.phase == "COUNTDOWN":
            self._enter_active_grill(room, now)
        elif room.phase == "ACTIVE_GRILL":
            self._enter_round_reveal(room, now)
        elif room.phase == "ROUND_REVEAL":
            if room.current_round + 1 < self.config.total_rounds:
                room.current_round += 1
                self._enter_countdown(room, now)
            else:
                self._enter_final_podium(room, now)

    def _enter_how_to_play(self, room: Room, now: float) -> None:
        room.phase = "HOW_TO_PLAY"
        room.phase_started_at = now
        room.phase_ends_at = now + self.config.how_to_play_sec
        self._broadcast(room)

    def _enter_countdown(self, room: Room, now: float) -> None:
        room.phase = "COUNTDOWN"
        room.phase_started_at = now
        room.phase_ends_at = now + self.config.countdown_sec
        self._broadcast(room)

    def _enter_active_grill(self, room: Room, now: float) -> None:
        room.phase = "ACTIVE_GRILL"
        room.phase_started_at = now
        # Always run the full round duration + grace buffer; never reveal early.
        room.phase_ends_at = (
            now + self.config.round_duration_sec + self.config.grace_sec
        )
        room.taps.setdefault(room.current_round, {})
        self._broadcast(room)

    def _enter_round_reveal(self, room: Room, now: float) -> None:
        rnd_idx = room.current_round
        c_val = room.perfect_centers[rnd_idx]
        rnd_taps = room.taps.get(rnd_idx, {})

        results: List[Dict] = []
        for player in room.players:
            tap_time = rnd_taps.get(player.id)
            scored = scoring.score_tap(c_val, tap_time)
            results.append(
                {
                    "player_id": player.id,
                    "nickname": player.nickname,
                    "is_host": player.is_host,
                    **scored,
                }
            )

        results.sort(
            key=lambda r: (
                r["displayed_score"],
                r["raw_deviation"],
                r["nickname"].lower(),
            )
        )
        avg_score = scoring.round2(
            sum(r["displayed_score"] for r in results) / max(1, len(results))
        )

        room.completed_rounds.append(
            {
                "round_index": rnd_idx,
                "round_number": rnd_idx + 1,
                "perfect_center": c_val,
                "perfect_window": [
                    scoring.round2(c_val - 0.50),
                    scoring.round2(c_val + 0.50),
                ],
                "results": results,
                "round_average": avg_score,
            }
        )

        room.phase = "ROUND_REVEAL"
        room.phase_started_at = now
        room.phase_ends_at = now + self.config.reveal_auto_sec
        self._broadcast(room)

    def _enter_final_podium(self, room: Room, now: float) -> None:
        players_dicts = [
            {"id": p.id, "nickname": p.nickname, "is_host": p.is_host}
            for p in room.players
        ]
        summary = scoring.compute_podium_and_group_score(
            players_dicts, room.completed_rounds
        )
        room.final_summary = summary

        if room.leaderboard_entry is None:
            room.leaderboard_entry = self.db.add_entry(
                restaurant=room.restaurant,
                group_name=room.group_name,
                group_score=summary["group_score"],
                group_raw_deviation=summary["group_raw_deviation"],
                player_count=summary["player_count"],
                order_ref=room.order_ref,
            )

        room.phase = "FINAL_PODIUM"
        room.phase_started_at = now
        room.phase_ends_at = None
        self._broadcast(room)

    def serialize_room(self, room: Room) -> Dict:
        """Serialize room state without leaking upcoming or active Perfect_Centers."""
        now = time.monotonic()
        remaining = (
            max(0.0, room.phase_ends_at - now) if room.phase_ends_at is not None else 0.0
        )
        tapped_ids = list(room.taps.get(room.current_round, {}).keys())

        return {
            "room_code": room.code,
            "restaurant": room.restaurant,
            "group_name": room.group_name,
            "order_ref": room.order_ref,
            "host_id": room.host_id,
            "phase": room.phase,
            "current_round": room.current_round,
            "total_rounds": self.config.total_rounds,
            "round_duration_sec": self.config.round_duration_sec,
            "phase_remaining_sec": round(remaining, 2),
            "phase_elapsed_sec": round(max(0.0, now - room.phase_started_at), 2),
            "players": [
                {"id": p.id, "nickname": p.nickname, "is_host": p.is_host}
                for p in room.players
            ],
            "tapped_player_ids": tapped_ids,
            "completed_rounds": room.completed_rounds,
            "final_summary": room.final_summary,
            "leaderboard_entry": room.leaderboard_entry,
            "version": room.version,
        }

    def _broadcast(self, room: Room) -> None:
        room.version += 1
        payload = json.dumps(self.serialize_room(room))
        dead: List[queue.Queue] = []
        for q in room.subscribers:
            try:
                q.put_nowait(payload)
            except queue.Full:
                dead.append(q)
        for q in dead:
            room.subscribers.discard(q)

    def create_room(
        self, restaurant: str, group_name: str, nickname: str, order_ref: str
    ) -> Tuple[str, str, Dict]:
        clean_restaurant = (
            restaurant if restaurant in RESTAURANTS else RESTAURANTS[0]
        )
        clean_group = (group_name or "").strip()[:32] or "PERi-PERi Table"
        clean_nick = (nickname or "").strip()[:20] or "Host"
        clean_order = (order_ref or "").strip()[:20] or f"ND-{random.randint(1000, 9999)}"

        with self.lock:
            code = _generate_room_code(set(self.rooms.keys()))
            host_id = uuid.uuid4().hex[:12]
            room = Room(
                code=code,
                restaurant=clean_restaurant,
                group_name=clean_group,
                order_ref=clean_order,
                host_id=host_id,
                perfect_centers=scoring.generate_perfect_centers(
                    self.config.total_rounds
                ),
                players=[Player(id=host_id, nickname=clean_nick, is_host=True)],
            )
            self.rooms[code] = room
            return code, host_id, self.serialize_room(room)

    def join_room(self, code: str, nickname: str) -> Tuple[str, Dict]:
        clean_nick = (nickname or "").strip()[:20]
        if not clean_nick:
            raise ValueError("Please enter a nickname.")

        with self.lock:
            room = self.rooms.get(code.upper())
            if room is None:
                raise KeyError("Room not found.")
            if room.phase != "LOBBY":
                raise PermissionError("Game has already started.")
            if len(room.players) >= self.config.max_players:
                raise PermissionError(
                    f"Table is full (max {self.config.max_players} players)."
                )

            existing_names = {p.nickname.lower() for p in room.players}
            candidate = clean_nick
            suffix = 2
            while candidate.lower() in existing_names:
                candidate = f"{clean_nick[:17]} {suffix}"
                suffix += 1

            player_id = uuid.uuid4().hex[:12]
            room.players.append(Player(id=player_id, nickname=candidate, is_host=False))
            self._broadcast(room)
            return player_id, self.serialize_room(room)

    def get_room_state(self, code: str) -> Dict:
        with self.lock:
            room = self.rooms.get(code.upper())
            if room is None:
                raise KeyError("Room not found.")
            return self.serialize_room(room)

    def start_game(self, code: str, player_id: str) -> Dict:
        with self.lock:
            room = self.rooms.get(code.upper())
            if room is None:
                raise KeyError("Room not found.")
            if player_id != room.host_id:
                raise PermissionError("Only the host can start the game.")
            if room.phase != "LOBBY":
                raise ValueError("Game already started.")
            self._enter_how_to_play(room, time.monotonic())
            return self.serialize_room(room)

    def advance_phase(self, code: str, player_id: str) -> Dict:
        with self.lock:
            room = self.rooms.get(code.upper())
            if room is None:
                raise KeyError("Room not found.")
            if player_id != room.host_id:
                raise PermissionError("Only the host can advance the round.")

            now = time.monotonic()
            if room.phase == "HOW_TO_PLAY":
                self._enter_countdown(room, now)
            elif room.phase == "ROUND_REVEAL":
                if room.current_round + 1 < self.config.total_rounds:
                    room.current_round += 1
                    self._enter_countdown(room, now)
                else:
                    self._enter_final_podium(room, now)
            else:
                raise ValueError("Cannot manually advance from this phase.")

            return self.serialize_room(room)

    def submit_tap(
        self, code: str, player_id: str, round_index: int, tap_time: float
    ) -> Dict:
        with self.lock:
            room = self.rooms.get(code.upper())
            if room is None:
                raise KeyError("Room not found.")
            if room.phase != "ACTIVE_GRILL":
                raise ValueError("Grill is not active right now.")
            if int(round_index) != room.current_round:
                raise ValueError("Round mismatch.")
            if not any(p.id == player_id for p in room.players):
                raise PermissionError("Player not in this room.")

            rnd_taps = room.taps.setdefault(room.current_round, {})
            if player_id in rnd_taps:
                return self.serialize_room(room)

            now = time.monotonic()
            server_elapsed = max(0.0, now - room.phase_started_at)

            # Anti-cheat sanity check: clamp impossible client timestamps against server clock.
            try:
                client_tap = float(tap_time)
            except (TypeError, ValueError):
                client_tap = server_elapsed

            if client_tap < 0.0 or client_tap > server_elapsed + 1.5:
                client_tap = min(self.config.round_duration_sec, server_elapsed)

            clamped = max(0.0, min(self.config.round_duration_sec, client_tap))
            rnd_taps[player_id] = scoring.round2(clamped)
            self._broadcast(room)
            return self.serialize_room(room)

    def subscribe(self, code: str) -> Tuple[queue.Queue, str]:
        with self.lock:
            room = self.rooms.get(code.upper())
            if room is None:
                raise KeyError("Room not found.")
            q: queue.Queue = queue.Queue(maxsize=32)
            room.subscribers.add(q)
            initial = json.dumps(self.serialize_room(room))
            return q, initial

    def unsubscribe(self, code: str, q: queue.Queue) -> None:
        with self.lock:
            room = self.rooms.get(code.upper())
            if room is not None:
                room.subscribers.discard(q)


class FlameGrillHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: Tuple[str, int],
        handler_cls: Any,
        manager: GameManager,
        db: LeaderboardDB,
        lan_ip: str,
    ) -> None:
        self.manager = manager
        self.db = db
        self.lan_ip = lan_ip
        super().__init__(server_address, handler_cls)

    def shutdown_all(self) -> None:
        self.manager.stop()
        self.shutdown()
        self.server_close()


class FlameGrillHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        # Suppress noisy per-request logs during tests unless needed.
        pass

    def _send_json(self, status: int, data: Any) -> None:
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_error_json(self, status: int, message: str) -> None:
        self._send_json(status, {"error": message})

    def _read_json_body(self) -> Dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def _serve_static(self, rel_path: str) -> None:
        safe_name = os.path.basename(rel_path)
        full_path = os.path.join(STATIC_DIR, safe_name)
        if not os.path.isfile(full_path):
            self._send_error_json(HTTPStatus.NOT_FOUND, "File not found.")
            return
        ctype, _ = mimetypes.guess_type(full_path)
        with open(full_path, "rb") as f:
            data = f.read()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", f"{ctype or 'application/octet-stream'}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        manager: GameManager = self.server.manager  # type: ignore[attr-defined]
        db: LeaderboardDB = self.server.db  # type: ignore[attr-defined]

        if path == "/":
            self.send_response(HTTPStatus.FOUND)
            self.send_header("Location", "/order.html")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        if path in ("/order.html", "/game.html", "/styles.css", "/app.js"):
            self._serve_static(path.lstrip("/"))
            return

        if path == "/health":
            self._send_json(HTTPStatus.OK, {"status": "ok"})
            return

        if path == "/api/config":
            port = self.server.server_port
            lan_ip = self.server.lan_ip  # type: ignore[attr-defined]
            self._send_json(
                HTTPStatus.OK,
                {
                    "restaurants": RESTAURANTS,
                    "lan_url": f"http://{lan_ip}:{port}",
                },
            )
            return

        if path == "/api/leaderboard":
            qs = parse_qs(parsed.query)
            restaurant = qs.get("restaurant", [RESTAURANTS[0]])[0]
            if restaurant not in RESTAURANTS:
                restaurant = RESTAURANTS[0]
            entries = db.get_leaderboard(restaurant)
            self._send_json(
                HTTPStatus.OK,
                {"restaurant": restaurant, "entries": entries},
            )
            return

        parts = [p for p in path.split("/") if p]
        if len(parts) == 3 and parts[:2] == ["api", "rooms"]:
            code = parts[2]
            try:
                state = manager.get_room_state(code)
            except KeyError as exc:
                self._send_error_json(HTTPStatus.NOT_FOUND, str(exc))
                return
            self._send_json(HTTPStatus.OK, state)
            return

        if len(parts) == 4 and parts[:2] == ["api", "rooms"] and parts[3] == "events":
            code = parts[2]
            try:
                q, initial_payload = manager.subscribe(code)
            except KeyError as exc:
                self._send_error_json(HTTPStatus.NOT_FOUND, str(exc))
                return

            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Accel-Buffering", "no")
            self.send_header("Connection", "close")
            self.end_headers()

            try:
                self.wfile.write(f"event: state\ndata: {initial_payload}\n\n".encode("utf-8"))
                self.wfile.flush()
                while not manager._stop_event.is_set():
                    try:
                        msg = q.get(timeout=10.0)
                    except queue.Empty:
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
                        continue
                    if msg is None:
                        break
                    self.wfile.write(f"event: state\ndata: {msg}\n\n".encode("utf-8"))
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                pass
            finally:
                manager.unsubscribe(code, q)
            return

        self._send_error_json(HTTPStatus.NOT_FOUND, "Endpoint not found.")

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        manager: GameManager = self.server.manager  # type: ignore[attr-defined]

        try:
            body = self._read_json_body()
        except (ValueError, UnicodeDecodeError):
            self._send_error_json(HTTPStatus.BAD_REQUEST, "Invalid JSON body.")
            return

        if path == "/api/rooms":
            code, host_id, state = manager.create_room(
                restaurant=body.get("restaurant", RESTAURANTS[0]),
                group_name=body.get("groupName", ""),
                nickname=body.get("nickname", ""),
                order_ref=body.get("orderRef", ""),
            )
            self._send_json(
                HTTPStatus.CREATED,
                {"roomCode": code, "playerId": host_id, "state": state},
            )
            return

        parts = [p for p in path.split("/") if p]
        if len(parts) == 4 and parts[:2] == ["api", "rooms"]:
            code, action = parts[2], parts[3]
            try:
                if action == "join":
                    player_id, state = manager.join_room(
                        code, body.get("nickname", "")
                    )
                    self._send_json(
                        HTTPStatus.OK,
                        {"roomCode": code.upper(), "playerId": player_id, "state": state},
                    )
                    return

                if action == "start":
                    state = manager.start_game(code, body.get("playerId", ""))
                    self._send_json(HTTPStatus.OK, {"state": state})
                    return

                if action == "advance":
                    state = manager.advance_phase(code, body.get("playerId", ""))
                    self._send_json(HTTPStatus.OK, {"state": state})
                    return

                if action == "tap":
                    state = manager.submit_tap(
                        code,
                        body.get("playerId", ""),
                        body.get("roundIndex", -1),
                        body.get("tapTime"),
                    )
                    self._send_json(HTTPStatus.OK, {"state": state})
                    return
            except KeyError as exc:
                self._send_error_json(HTTPStatus.NOT_FOUND, str(exc))
                return
            except PermissionError as exc:
                self._send_error_json(HTTPStatus.FORBIDDEN, str(exc))
                return
            except ValueError as exc:
                self._send_error_json(HTTPStatus.BAD_REQUEST, str(exc))
                return

        self._send_error_json(HTTPStatus.NOT_FOUND, "Endpoint not found.")


def create_server(
    host: str = "0.0.0.0",
    port: int = 8000,
    db_path: str = "leaderboard.db",
    config: Optional[GameConfig] = None,
) -> FlameGrillHTTPServer:
    """Create and initialize the Flame Grill HTTP server."""
    db = LeaderboardDB(db_path=db_path)
    db.seed_if_empty()
    manager = GameManager(db=db, config=config)
    lan_ip = _detect_lan_ip()
    return FlameGrillHTTPServer((host, port), FlameGrillHandler, manager, db, lan_ip)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    srv = create_server(host="0.0.0.0", port=port)
    print("Nando's Flame Grill MVP running at:", flush=True)
    print(f"  Local: http://localhost:{srv.server_port}/order.html", flush=True)
    print(f"  LAN:   http://{srv.lan_ip}:{srv.server_port}/order.html", flush=True)
    print("Press Ctrl+C to stop.", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
        srv.shutdown_all()
        srv.db.close()
