(function () {
  "use strict";

  const RANDOM_GROUPS = [
    "Extra Hot Squad",
    "PERi-PERi Legends",
    "Garlic & Herb Crew",
    "Butterfly Breasties",
    "Flame Grillerz",
    "Lemon & Herb Table",
    "Wing Command",
    "Hot Honey Gang",
  ];

  const STORAGE_KEY = "nandos_flame_grill_session";

  const state = {
    config: { restaurants: ["Nando's Soho"], lan_url: window.location.origin },
    roomCode: null,
    playerId: null,
    room: null,
    eventSource: null,
    pollTimer: null,
    grillRaf: null,
    grillRoundStarted: null,
    grillStartPerf: null,
    tappedRound: null,
    localTapTime: null,
    uiTickTimer: null,
    podiumLeaderboardLoadedFor: null,
  };

  const els = {
    headerRoomBadge: document.getElementById("headerRoomBadge"),
    errorBanner: document.getElementById("errorBanner"),

    screenSetup: document.getElementById("screenSetup"),
    setupTitle: document.getElementById("setupTitle"),
    setupSubtitle: document.getElementById("setupSubtitle"),
    hostSetupBox: document.getElementById("hostSetupBox"),
    friendJoinBox: document.getElementById("friendJoinBox"),
    setupRestaurant: document.getElementById("setupRestaurant"),
    hostNickname: document.getElementById("hostNickname"),
    groupNameInput: document.getElementById("groupNameInput"),
    randomGroupBtn: document.getElementById("randomGroupBtn"),
    createLobbyBtn: document.getElementById("createLobbyBtn"),
    playSoloBtn: document.getElementById("playSoloBtn"),
    showJoinFormBtn: document.getElementById("showJoinFormBtn"),
    joinRoomCode: document.getElementById("joinRoomCode"),
    joinNickname: document.getElementById("joinNickname"),
    joinRoomBtn: document.getElementById("joinRoomBtn"),
    backToHostBtn: document.getElementById("backToHostBtn"),

    screenLobby: document.getElementById("screenLobby"),
    lobbyRestaurant: document.getElementById("lobbyRestaurant"),
    lobbyGroupName: document.getElementById("lobbyGroupName"),
    lobbyRoomCode: document.getElementById("lobbyRoomCode"),
    lobbyQrImg: document.getElementById("lobbyQrImg"),
    lobbyQrFallback: document.getElementById("lobbyQrFallback"),
    qrFallbackCode: document.getElementById("qrFallbackCode"),
    copyLinkBtn: document.getElementById("copyLinkBtn"),
    openFriendTabBtn: document.getElementById("openFriendTabBtn"),
    copyFeedback: document.getElementById("copyFeedback"),
    lobbyPlayerCount: document.getElementById("lobbyPlayerCount"),
    lobbyPlayerList: document.getElementById("lobbyPlayerList"),
    hostStartWrap: document.getElementById("hostStartWrap"),
    startGameBtn: document.getElementById("startGameBtn"),
    guestWaitWrap: document.getElementById("guestWaitWrap"),

    screenHowToPlay: document.getElementById("screenHowToPlay"),
    howToCountdown: document.getElementById("howToCountdown"),
    skipHowToBtn: document.getElementById("skipHowToBtn"),

    screenCountdown: document.getElementById("screenCountdown"),
    countdownRoundBadge: document.getElementById("countdownRoundBadge"),
    countdownNumber: document.getElementById("countdownNumber"),

    screenActiveGrill: document.getElementById("screenActiveGrill"),
    grillRoundBadge: document.getElementById("grillRoundBadge"),
    grillTapProgress: document.getElementById("grillTapProgress"),
    grillTimer: document.getElementById("grillTimer"),
    pullGrillBtn: document.getElementById("pullGrillBtn"),
    pulledSuspenseBox: document.getElementById("pulledSuspenseBox"),
    pulledAtText: document.getElementById("pulledAtText"),

    screenReveal: document.getElementById("screenReveal"),
    revealRoundBadge: document.getElementById("revealRoundBadge"),
    revealAutoTimer: document.getElementById("revealAutoTimer"),
    myStageBadge: document.getElementById("myStageBadge"),
    myStageScore: document.getElementById("myStageScore"),
    myStageDetail: document.getElementById("myStageDetail"),
    revealCenterLabel: document.getElementById("revealCenterLabel"),
    targetBarTrack: document.getElementById("targetBarTrack"),
    targetMarkersLayer: document.getElementById("targetMarkersLayer"),
    roundTableAvg: document.getElementById("roundTableAvg"),
    revealResultsList: document.getElementById("revealResultsList"),
    nextRoundBtn: document.getElementById("nextRoundBtn"),
    guestRevealWait: document.getElementById("guestRevealWait"),

    screenPodium: document.getElementById("screenPodium"),
    podiumRestaurantPill: document.getElementById("podiumRestaurantPill"),
    podiumGroupTitle: document.getElementById("podiumGroupTitle"),
    podiumGroupScore: document.getElementById("podiumGroupScore"),
    podiumGroupRank: document.getElementById("podiumGroupRank"),
    podiumList: document.getElementById("podiumList"),
    leaderboardHeading: document.getElementById("leaderboardHeading"),
    leaderboardList: document.getElementById("leaderboardList"),
    playAgainBtn: document.getElementById("playAgainBtn"),
  };

  function showError(msg) {
    if (!msg) {
      els.errorBanner.classList.add("hidden");
      els.errorBanner.textContent = "";
      return;
    }
    els.errorBanner.textContent = msg;
    els.errorBanner.classList.remove("hidden");
  }

  function saveSession() {
    if (state.roomCode && state.playerId) {
      sessionStorage.setItem(
        STORAGE_KEY,
        JSON.stringify({ roomCode: state.roomCode, playerId: state.playerId })
      );
    }
  }

  function clearSession() {
    sessionStorage.removeItem(STORAGE_KEY);
    if (state.eventSource) {
      state.eventSource.close();
      state.eventSource = null;
    }
    if (state.pollTimer) {
      clearInterval(state.pollTimer);
      state.pollTimer = null;
    }
    stopGrillLoop();
    state.roomCode = null;
    state.playerId = null;
    state.room = null;
    state.tappedRound = null;
    state.localTapTime = null;
    state.podiumLeaderboardLoadedFor = null;
  }

  async function apiJson(url, method = "GET", body = null) {
    const opts = { method, headers: {} };
    if (body !== null) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    const res = await fetch(url, opts);
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.error || "Request failed");
    }
    return data;
  }

  function randomGroupName() {
    return RANDOM_GROUPS[Math.floor(Math.random() * RANDOM_GROUPS.length)];
  }

  function showOnlyScreen(screenEl) {
    [
      els.screenSetup,
      els.screenLobby,
      els.screenHowToPlay,
      els.screenCountdown,
      els.screenActiveGrill,
      els.screenReveal,
      els.screenPodium,
    ].forEach((el) => el.classList.add("hidden"));
    screenEl.classList.remove("hidden");
  }

  function isHost() {
    return state.room && state.playerId === state.room.host_id;
  }

  function getJoinUrl(forQr) {
    const base =
      forQr &&
      (window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1") &&
      state.config.lan_url
        ? state.config.lan_url
        : window.location.origin;
    return `${base}/game.html?room=${encodeURIComponent(state.room.room_code)}`;
  }

  function connectRoomStream() {
    if (state.eventSource) {
      state.eventSource.close();
      state.eventSource = null;
    }
    if (state.pollTimer) {
      clearInterval(state.pollTimer);
      state.pollTimer = null;
    }

    const code = state.roomCode;
    if (!code) return;

    const es = new EventSource(`/api/rooms/${encodeURIComponent(code)}/events`);
    state.eventSource = es;

    es.addEventListener("state", (evt) => {
      try {
        const roomData = JSON.parse(evt.data);
        applyRoomState(roomData);
      } catch (err) {
        console.error(err);
      }
    });

    es.onerror = () => {
      if (!state.pollTimer && state.roomCode) {
        state.pollTimer = setInterval(async () => {
          if (!state.roomCode) return;
          try {
            const roomData = await apiJson(`/api/rooms/${encodeURIComponent(state.roomCode)}`);
            applyRoomState(roomData);
          } catch (_) {
            // Keep retrying silently on transient errors.
          }
        }, 1000);
      }
    };
  }

  function stopGrillLoop() {
    if (state.grillRaf) {
      cancelAnimationFrame(state.grillRaf);
      state.grillRaf = null;
    }
  }

  function startGrillLoop(room) {
    if (state.grillRoundStarted === room.current_round && state.grillRaf) {
      return;
    }
    stopGrillLoop();
    state.grillRoundStarted = room.current_round;
    state.grillStartPerf = performance.now() - (room.phase_elapsed_sec || 0) * 1000;

    function tick() {
      if (!state.room || state.room.phase !== "ACTIVE_GRILL") {
        stopGrillLoop();
        return;
      }
      const elapsed = Math.min(
        state.room.round_duration_sec,
        Math.max(0, (performance.now() - state.grillStartPerf) / 1000)
      );
      els.grillTimer.textContent = `${elapsed.toFixed(2)}s`;
      state.grillRaf = requestAnimationFrame(tick);
    }
    state.grillRaf = requestAnimationFrame(tick);
  }

  function renderLobby(room) {
    showOnlyScreen(els.screenLobby);
    els.lobbyRestaurant.textContent = room.restaurant;
    els.lobbyGroupName.textContent = room.group_name;
    els.lobbyRoomCode.textContent = room.room_code;
    els.qrFallbackCode.textContent = room.room_code;

    const qrJoinUrl = getJoinUrl(true);
    const qrSrc = `https://api.qrserver.com/v1/create-qr-code/?size=200x200&data=${encodeURIComponent(qrJoinUrl)}`;
    if (els.lobbyQrImg.getAttribute("src") !== qrSrc) {
      els.lobbyQrImg.classList.remove("hidden");
      els.lobbyQrFallback.classList.add("hidden");
      els.lobbyQrImg.src = qrSrc;
    }

    els.lobbyPlayerCount.textContent = String(room.players.length);
    els.lobbyPlayerList.innerHTML = "";
    room.players.forEach((p) => {
      const li = document.createElement("li");
      li.className = "player-item";
      const left = document.createElement("strong");
      left.textContent = p.nickname + (p.id === state.playerId ? " (You)" : "");
      const badge = document.createElement("span");
      badge.className = p.is_host ? "pill pill-warm" : "pill pill-muted";
      badge.textContent = p.is_host ? "Host" : "Ready";
      li.appendChild(left);
      li.appendChild(badge);
      els.lobbyPlayerList.appendChild(li);
    });

    if (isHost()) {
      els.hostStartWrap.classList.remove("hidden");
      els.guestWaitWrap.classList.add("hidden");
      const count = room.players.length;
      els.startGameBtn.textContent = `🔥 Start Game (${count} ${count === 1 ? "Player" : "Players"})`;
    } else {
      els.hostStartWrap.classList.add("hidden");
      els.guestWaitWrap.classList.remove("hidden");
    }
  }

  function renderHowToPlay(room) {
    showOnlyScreen(els.screenHowToPlay);
    els.howToCountdown.textContent = String(Math.max(1, Math.ceil(room.phase_remaining_sec)));
    els.skipHowToBtn.classList.toggle("hidden", !isHost());
  }

  function renderCountdown(room) {
    showOnlyScreen(els.screenCountdown);
    els.countdownRoundBadge.textContent = `Round ${room.current_round + 1} of ${room.total_rounds}`;
    els.countdownNumber.textContent = String(Math.max(1, Math.ceil(room.phase_remaining_sec)));
  }

  function renderActiveGrill(room) {
    showOnlyScreen(els.screenActiveGrill);
    els.grillRoundBadge.textContent = `Round ${room.current_round + 1} of ${room.total_rounds}`;
    const tappedIds = room.tapped_player_ids || [];
    els.grillTapProgress.textContent = `${tappedIds.length} / ${room.players.length} pulled`;

    const alreadyTapped =
      tappedIds.includes(state.playerId) || state.tappedRound === room.current_round;

    if (alreadyTapped) {
      els.pullGrillBtn.disabled = true;
      els.pullGrillBtn.textContent = "⏳ CHICKEN PULLED — LID LOCKED";
      els.pulledSuspenseBox.classList.remove("hidden");
      const shownTap =
        state.tappedRound === room.current_round && state.localTapTime !== null
          ? `${state.localTapTime.toFixed(2)}s`
          : "locked";
      els.pulledAtText.textContent = `Pulled at ${shownTap}!`;
    } else {
      els.pullGrillBtn.disabled = false;
      els.pullGrillBtn.textContent = "🔥 PULL OFF GRILL!";
      els.pulledSuspenseBox.classList.add("hidden");
    }

    startGrillLoop(room);
  }

  function renderReveal(room) {
    stopGrillLoop();
    showOnlyScreen(els.screenReveal);
    const rnd = room.completed_rounds[room.completed_rounds.length - 1];
    if (!rnd) return;

    els.revealRoundBadge.textContent = `Round ${rnd.round_number} of ${room.total_rounds} Reveal`;
    els.revealAutoTimer.textContent = `Next in ${Math.max(0, Math.ceil(room.phase_remaining_sec))}s`;
    els.roundTableAvg.textContent = `Avg: ${rnd.round_average.toFixed(2)}s`;

    const mine = rnd.results.find((r) => r.player_id === state.playerId) || rnd.results[0];
    if (mine) {
      els.myStageBadge.className = `stage-badge stage-${mine.stage}`;
      els.myStageBadge.textContent = mine.stage === "PERFECT" ? "PERFECT! 🔥" : mine.stage;
      els.myStageScore.textContent = `+${mine.displayed_score.toFixed(2)}s`;
      const tapStr = mine.timed_out
        ? "Timed out (AFK)"
        : `Tapped at ${mine.tap_time.toFixed(2)}s`;
      els.myStageDetail.textContent = `${tapStr} · Perfect center was ${rnd.perfect_center.toFixed(2)}s`;
    }

    // Build proportional 0.00s - 10.00s bar
    const c = rnd.perfect_center;
    const rawW = Math.max(0, c - 1.0) * 10;
    const underW = 0.5 * 10;
    const perfW = 1.0 * 10;
    const overW = 0.5 * 10;
    const burntW = Math.max(0, 10.0 - (c + 1.0)) * 10;

    els.revealCenterLabel.textContent = `Perfect: ${rnd.perfect_window[0].toFixed(2)}s – ${rnd.perfect_window[1].toFixed(2)}s`;
    els.targetBarTrack.innerHTML = `
      <div class="zone-seg zone-raw" style="width:${rawW}%"></div>
      <div class="zone-seg zone-under" style="width:${underW}%"></div>
      <div class="zone-seg zone-perfect" style="width:${perfW}%"></div>
      <div class="zone-seg zone-over" style="width:${overW}%"></div>
      <div class="zone-seg zone-burnt" style="width:${burntW}%"></div>
    `;

    els.targetMarkersLayer.innerHTML = "";
    rnd.results.forEach((r, idx) => {
      if (r.tap_time === null || r.tap_time === undefined) return;
      const pct = Math.min(97, Math.max(3, (r.tap_time / 10.0) * 100));
      const marker = document.createElement("div");
      marker.className = "tap-marker" + (r.player_id === state.playerId ? " is-me" : "");
      marker.style.left = `${pct}%`;
      marker.style.top = `${(idx % 2) * 18}px`;
      marker.innerHTML = `<div class="tap-pin"></div><span>${escapeHtml(r.nickname)} (${r.tap_time.toFixed(2)}s)</span>`;
      els.targetMarkersLayer.appendChild(marker);
    });

    els.revealResultsList.innerHTML = "";
    rnd.results.forEach((r) => {
      const li = document.createElement("li");
      li.className = "result-item" + (r.player_id === state.playerId ? " is-me" : "");
      const tapLabel = r.timed_out ? "AFK / No tap" : `${r.tap_time.toFixed(2)}s`;
      li.innerHTML = `
        <div>
          <strong>${escapeHtml(r.nickname)}</strong>
          <div class="muted-sm">${tapLabel} · ${r.stage}</div>
        </div>
        <div class="lb-score">+${r.displayed_score.toFixed(2)}s</div>
      `;
      els.revealResultsList.appendChild(li);
    });

    if (isHost()) {
      els.nextRoundBtn.classList.remove("hidden");
      els.guestRevealWait.classList.add("hidden");
      els.nextRoundBtn.textContent =
        room.current_round + 1 < room.total_rounds ? "Next Round →" : "Final Podium →";
    } else {
      els.nextRoundBtn.classList.add("hidden");
      els.guestRevealWait.classList.remove("hidden");
    }
  }

  async function renderPodium(room) {
    stopGrillLoop();
    showOnlyScreen(els.screenPodium);
    const summary = room.final_summary;
    if (!summary) return;

    els.podiumRestaurantPill.textContent = room.restaurant;
    els.podiumGroupTitle.textContent = `${room.group_name} — Final Score`;
    els.podiumGroupScore.textContent = `${summary.group_score.toFixed(2)}s`;

    const lbEntry = room.leaderboard_entry;
    if (lbEntry) {
      els.podiumGroupRank.textContent = `Ranked #${lbEntry.rank} of ${lbEntry.total_entries} at ${room.restaurant}!`;
    } else {
      els.podiumGroupRank.textContent = "";
    }

    els.podiumList.innerHTML = "";
    summary.podium.forEach((p) => {
      const li = document.createElement("li");
      li.className = "result-item" + (p.player_id === state.playerId ? " is-me" : "");
      li.innerHTML = `
        <div>
          <strong>#${p.rank} ${escapeHtml(p.nickname)}</strong>
          <div class="muted-sm">${p.perfect_count}/3 Perfect · Raw diff: ${p.total_raw_deviation.toFixed(2)}s</div>
        </div>
        <div class="lb-score">${p.total_score.toFixed(2)}s</div>
      `;
      els.podiumList.appendChild(li);
    });

    els.leaderboardHeading.textContent = `${room.restaurant} Leaderboard`;
    if (state.podiumLeaderboardLoadedFor !== room.room_code) {
      state.podiumLeaderboardLoadedFor = room.room_code;
      try {
        const data = await apiJson(
          `/api/leaderboard?restaurant=${encodeURIComponent(room.restaurant)}`
        );
        els.leaderboardList.innerHTML = "";
        (data.entries || []).forEach((entry) => {
          const isOurs = lbEntry && entry.id === lbEntry.id;
          const row = document.createElement("div");
          row.className = "lb-row" + (isOurs ? " is-current-group" : "");
          row.innerHTML = `
            <div class="lb-left">
              <span class="lb-rank">#${entry.rank}</span>
              <div>
                <strong>${escapeHtml(entry.group_name)}</strong>
                <div class="muted-sm">${entry.player_count} ${entry.player_count === 1 ? "player" : "players"}</div>
              </div>
            </div>
            <div class="lb-score">${entry.group_score.toFixed(2)}s</div>
          `;
          els.leaderboardList.appendChild(row);
        });
      } catch (err) {
        els.leaderboardList.innerHTML = `<div class="muted-sm">Could not load leaderboard.</div>`;
      }
    }
  }

  function applyRoomState(room) {
    state.room = room;
    els.headerRoomBadge.textContent = `Room ${room.room_code}`;
    els.headerRoomBadge.classList.remove("hidden");

    if (room.phase === "LOBBY") renderLobby(room);
    else if (room.phase === "HOW_TO_PLAY") renderHowToPlay(room);
    else if (room.phase === "COUNTDOWN") renderCountdown(room);
    else if (room.phase === "ACTIVE_GRILL") renderActiveGrill(room);
    else if (room.phase === "ROUND_REVEAL") renderReveal(room);
    else if (room.phase === "FINAL_PODIUM") renderPodium(room);
  }

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  async function createGame({ solo }) {
    showError("");
    const restaurant = els.setupRestaurant.value;
    const nickname = els.hostNickname.value.trim() || "Host";
    const groupName = els.groupNameInput.value.trim() || randomGroupName();
    const params = new URLSearchParams(window.location.search);
    const orderRef = params.get("order") || "";

    try {
      const data = await apiJson("/api/rooms", "POST", {
        restaurant,
        groupName,
        nickname,
        orderRef,
      });
      state.roomCode = data.roomCode;
      state.playerId = data.playerId;
      saveSession();
      connectRoomStream();
      applyRoomState(data.state);

      if (solo) {
        const started = await apiJson(
          `/api/rooms/${encodeURIComponent(state.roomCode)}/start`,
          "POST",
          { playerId: state.playerId }
        );
        applyRoomState(started.state);
      }
    } catch (err) {
      showError(err.message);
    }
  }

  async function joinGame() {
    showError("");
    const code = els.joinRoomCode.value.trim().toUpperCase();
    const nickname = els.joinNickname.value.trim();
    if (!code) {
      showError("Please enter a room code.");
      return;
    }
    if (!nickname) {
      showError("Please enter your nickname.");
      return;
    }

    try {
      const data = await apiJson(`/api/rooms/${encodeURIComponent(code)}/join`, "POST", {
        nickname,
      });
      state.roomCode = data.roomCode;
      state.playerId = data.playerId;
      saveSession();
      connectRoomStream();
      applyRoomState(data.state);
    } catch (err) {
      showError(err.message);
    }
  }

  async function handlePullGrill(evt) {
    evt.preventDefault();
    if (!state.room || state.room.phase !== "ACTIVE_GRILL") return;
    if (state.tappedRound === state.room.current_round) return;

    const tapTime = Math.min(
      state.room.round_duration_sec,
      Math.max(0, (performance.now() - state.grillStartPerf) / 1000)
    );
    state.tappedRound = state.room.current_round;
    state.localTapTime = Math.round(tapTime * 100) / 100;

    els.pullGrillBtn.disabled = true;
    els.pullGrillBtn.textContent = "⏳ CHICKEN PULLED — LID LOCKED";
    els.pulledSuspenseBox.classList.remove("hidden");
    els.pulledAtText.textContent = `Pulled at ${state.localTapTime.toFixed(2)}s!`;

    try {
      const data = await apiJson(
        `/api/rooms/${encodeURIComponent(state.roomCode)}/tap`,
        "POST",
        {
          playerId: state.playerId,
          roundIndex: state.room.current_round,
          tapTime: state.localTapTime,
        }
      );
      applyRoomState(data.state);
    } catch (err) {
      showError(err.message);
    }
  }

  function wireEvents() {
    els.randomGroupBtn.addEventListener("click", () => {
      els.groupNameInput.value = randomGroupName();
    });

    els.createLobbyBtn.addEventListener("click", () => createGame({ solo: false }));
    els.playSoloBtn.addEventListener("click", () => createGame({ solo: true }));

    els.showJoinFormBtn.addEventListener("click", () => {
      showError("");
      els.hostSetupBox.classList.add("hidden");
      els.friendJoinBox.classList.remove("hidden");
    });

    els.backToHostBtn.addEventListener("click", () => {
      showError("");
      els.friendJoinBox.classList.add("hidden");
      els.hostSetupBox.classList.remove("hidden");
    });

    els.joinRoomBtn.addEventListener("click", joinGame);

    els.lobbyQrImg.addEventListener("error", () => {
      els.lobbyQrImg.classList.add("hidden");
      els.lobbyQrFallback.classList.remove("hidden");
    });

    els.copyLinkBtn.addEventListener("click", async () => {
      if (!state.room) return;
      const url = getJoinUrl(false);
      try {
        await navigator.clipboard.writeText(url);
        els.copyFeedback.textContent = "Join link copied!";
        els.copyFeedback.classList.remove("hidden");
        setTimeout(() => els.copyFeedback.classList.add("hidden"), 2000);
      } catch (_) {
        els.copyFeedback.textContent = url;
        els.copyFeedback.classList.remove("hidden");
      }
    });

    els.openFriendTabBtn.addEventListener("click", () => {
      if (!state.room) return;
      window.open(getJoinUrl(false), "_blank");
    });

    els.startGameBtn.addEventListener("click", async () => {
      try {
        const data = await apiJson(
          `/api/rooms/${encodeURIComponent(state.roomCode)}/start`,
          "POST",
          { playerId: state.playerId }
        );
        applyRoomState(data.state);
      } catch (err) {
        showError(err.message);
      }
    });

    els.skipHowToBtn.addEventListener("click", async () => {
      try {
        const data = await apiJson(
          `/api/rooms/${encodeURIComponent(state.roomCode)}/advance`,
          "POST",
          { playerId: state.playerId }
        );
        applyRoomState(data.state);
      } catch (err) {
        showError(err.message);
      }
    });

    els.pullGrillBtn.addEventListener("pointerdown", handlePullGrill);

    els.nextRoundBtn.addEventListener("click", async () => {
      try {
        const data = await apiJson(
          `/api/rooms/${encodeURIComponent(state.roomCode)}/advance`,
          "POST",
          { playerId: state.playerId }
        );
        applyRoomState(data.state);
      } catch (err) {
        showError(err.message);
      }
    });

    els.playAgainBtn.addEventListener("click", () => {
      clearSession();
      els.headerRoomBadge.classList.add("hidden");
      els.groupNameInput.value = randomGroupName();
      els.friendJoinBox.classList.add("hidden");
      els.hostSetupBox.classList.remove("hidden");
      showOnlyScreen(els.screenSetup);
    });

    // Smoothly decrement visible countdown labels between SSE ticks.
    state.uiTickTimer = setInterval(() => {
      if (!state.room) return;
      if (
        state.room.phase === "HOW_TO_PLAY" ||
        state.room.phase === "COUNTDOWN" ||
        state.room.phase === "ROUND_REVEAL"
      ) {
        state.room.phase_remaining_sec = Math.max(0, state.room.phase_remaining_sec - 0.25);
        if (state.room.phase === "HOW_TO_PLAY") {
          els.howToCountdown.textContent = String(
            Math.max(1, Math.ceil(state.room.phase_remaining_sec))
          );
        } else if (state.room.phase === "COUNTDOWN") {
          els.countdownNumber.textContent = String(
            Math.max(1, Math.ceil(state.room.phase_remaining_sec))
          );
        } else if (state.room.phase === "ROUND_REVEAL") {
          els.revealAutoTimer.textContent = `Next in ${Math.max(0, Math.ceil(state.room.phase_remaining_sec))}s`;
        }
      }
    }, 250);
  }

  async function init() {
    wireEvents();

    try {
      const cfg = await apiJson("/api/config");
      state.config = cfg;
    } catch (_) {
      // Keep defaults.
    }

    els.setupRestaurant.innerHTML = "";
    (state.config.restaurants || ["Nando's Soho"]).forEach((r) => {
      const opt = document.createElement("option");
      opt.value = r;
      opt.textContent = r;
      els.setupRestaurant.appendChild(opt);
    });

    const params = new URLSearchParams(window.location.search);
    const paramRest = params.get("restaurant");
    if (paramRest && state.config.restaurants.includes(paramRest)) {
      els.setupRestaurant.value = paramRest;
    }
    els.groupNameInput.value = randomGroupName();

    const paramRoom = params.get("room");
    const savedRaw = sessionStorage.getItem(STORAGE_KEY);
    if (savedRaw) {
      try {
        const saved = JSON.parse(savedRaw);
        if (saved.roomCode && saved.playerId && (!paramRoom || paramRoom.toUpperCase() === saved.roomCode)) {
          const roomData = await apiJson(`/api/rooms/${encodeURIComponent(saved.roomCode)}`);
          if (roomData.players.some((p) => p.id === saved.playerId)) {
            state.roomCode = saved.roomCode;
            state.playerId = saved.playerId;
            connectRoomStream();
            applyRoomState(roomData);
            return;
          }
        }
      } catch (_) {
        sessionStorage.removeItem(STORAGE_KEY);
      }
    }

    if (paramRoom) {
      els.joinRoomCode.value = paramRoom.toUpperCase();
      els.hostSetupBox.classList.add("hidden");
      els.friendJoinBox.classList.remove("hidden");
    }
    showOnlyScreen(els.screenSetup);
  }

  init();
})();
