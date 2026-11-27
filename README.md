# Nando's Flame Grill Challenge — Web Prototype MVP

A zero-dependency web prototype of the post-order Nando's Flame Grill mini-game.

## Features
- **Post-Order Redirect Flow** (`order.html` → `game.html`) simulating a Nando's order confirmation screen.
- **Smoke-Hidden Active Grill (Option B)**: 3 rounds of 10.00s each with purely decorative smoke and a locked reveal until the full 10.00s round completes.
- **Anti-Cheat Server Timing**: Secret `Perfect_Center` windows (`4.00s`–`8.50s`) stay strictly on the server until `ROUND_REVEAL`.
- **Solo & Multiplayer Tables**: Host chooses a Group Name, shares a QR code / join link (or clicks **＋ Open Friend Tab** locally), and starts the game when everyone is ready.
- **Golf Scoring & Per-Restaurant Leaderboard**: Lowest average deviation wins, persisted per restaurant in SQLite (`leaderboard.db`).

## Quick Start

```powershell
py server.py
```

Then open [http://localhost:8000/order.html](http://localhost:8000/order.html) in your browser.

### Testing Multiplayer
- On the Lobby screen, click **＋ Open Friend Tab** to test two players side-by-side on the same machine (uses `sessionStorage` per tab).
- Or scan the QR code from a phone on the same Wi-Fi network (served via your LAN IP on port `8000`).

## Run Automated Tests

```powershell
py -m unittest discover -v
```

## Deploy to Render

1. Create a new GitHub repository and push the `main` branch:
   ```powershell
   git remote add origin https://github.com/<your-username>/<your-repo>.git
   git push -u origin main
   ```
2. In [Render](https://render.com):
   - **Option A (Blueprint):** Click **New → Blueprint**, select your repo, and Render will automatically read [render.yaml](render.yaml).
   - **Option B (Web Service):** Click **New → Web Service**, select your repo, set **Runtime** to `Python 3`, leave **Build Command** blank, set **Start Command** to `python server.py`, and keep **Instances** at `1`.
3. Once deployed, share `https://<your-app>.onrender.com/order.html` with your teammates!

