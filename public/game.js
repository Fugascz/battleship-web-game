const fleetNames = ["Letadlová loď", "Bitevní loď", "Křižník", "Ponorka", "Člun"];
const alphabet = "ABCDEFGHIJ";
const elements = {
  lobby: document.querySelector("#lobby"),
  game: document.querySelector("#game"),
  createForm: document.querySelector("#create-form"),
  joinForm: document.querySelector("#join-form"),
  createTab: document.querySelector("#create-tab"),
  joinTab: document.querySelector("#join-tab"),
  lobbyError: document.querySelector("#lobby-error"),
  roomCode: document.querySelector("#display-code"),
  gameStatus: document.querySelector("#game-status"),
  placementTools: document.querySelector("#placement-tools"),
  fleetList: document.querySelector("#fleet-list"),
  rotateButton: document.querySelector("#rotate-button"),
  ownBoard: document.querySelector("#own-board"),
  enemyBoard: document.querySelector("#enemy-board"),
  ownTitle: document.querySelector("#own-title"),
  enemyTitle: document.querySelector("#enemy-title"),
  ownCount: document.querySelector("#own-count"),
  enemyCount: document.querySelector("#enemy-count"),
  toast: document.querySelector("#toast"),
};

let session = readSavedSession();
let currentState = null;
let orientation = "horizontal";
let selectedShip = null;
let pollTimer = null;
let toastTimer = null;
let busy = false;

function readSavedSession() {
  try {
    const saved = JSON.parse(sessionStorage.getItem("lode-session"));
    return saved && typeof saved.code === "string" && typeof saved.playerId === "string"
      ? saved
      : null;
  } catch {
    return null;
  }
}

async function request(path, data) {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  let result;
  try {
    result = await response.json();
  } catch {
    throw new Error("Server poslal nečitelnou odpověď.");
  }
  if (!response.ok) throw new Error(result.error || "Požadavek se nepodařilo dokončit.");
  return result;
}

function displayError(message) {
  elements.lobbyError.textContent = message;
}

function showToast(message) {
  elements.toast.textContent = message;
  elements.toast.classList.add("visible");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => elements.toast.classList.remove("visible"), 3500);
}

function saveSession(value) {
  session = value;
  sessionStorage.setItem("lode-session", JSON.stringify(value));
}

function showLobby() {
  elements.game.classList.add("hidden");
  elements.lobby.classList.remove("hidden");
  clearInterval(pollTimer);
}

async function enterGame(value) {
  saveSession(value);
  elements.lobby.classList.add("hidden");
  elements.game.classList.remove("hidden");
  elements.roomCode.textContent = value.code;
  await refreshState();
  clearInterval(pollTimer);
  pollTimer = setInterval(refreshState, 1200);
}

function sessionPayload() {
  return { code: session.code, playerId: session.playerId };
}

async function refreshState() {
  if (!session) return;
  try {
    const nextState = await request("/api/state", sessionPayload());
    if (JSON.stringify(nextState) !== JSON.stringify(currentState)) {
      currentState = nextState;
      render();
    }
  } catch (error) {
    if (error.message.includes("relace") || error.message.includes("neexistuje")) {
      sessionStorage.removeItem("lode-session");
      session = null;
      showLobby();
      displayError(error.message);
    } else {
      showToast(error.message);
    }
  }
}

function render() {
  if (!currentState) return;
  const state = currentState;
  const placing = state.phase === "placing" && !state.youReady && !!state.opponent;
  const remainingShips = state.fleet.filter((ship) => ship.cells.length === 0);
  if (!selectedShip || !remainingShips.some((ship) => ship.id === selectedShip)) {
    selectedShip = remainingShips.length ? remainingShips[0].id : null;
  }

  elements.roomCode.textContent = state.code;
  elements.ownTitle.textContent = state.you;
  elements.enemyTitle.textContent = state.opponent || "Čeká se na hráče";
  elements.ownCount.textContent = state.opponent
    ? `${state.ownRemaining} políček flotily`
    : "soupeř se připojuje";
  elements.enemyCount.textContent = state.opponent
    ? `${state.opponentRemaining} políček flotily`
    : "připrav svou flotilu";

  elements.placementTools.classList.toggle("hidden", !placing);
  elements.fleetList.replaceChildren();
  if (placing) {
    state.fleet.forEach((ship, index) => {
      const chip = document.createElement("span");
      chip.className = "fleet-chip";
      if (ship.cells.length) chip.classList.add("placed");
      else if (ship.id === selectedShip) chip.classList.add("active");
      chip.textContent = `${fleetNames[index]} · ${ship.length}`;
      elements.fleetList.append(chip);
    });
  }

  if (state.phase === "waiting") {
    setStatus("Místnost je připravená. Pošli kód kamarádovi a počkej, až se připojí.", "waiting");
  } else if (state.phase === "placing" && placing) {
    setStatus(
      state.opponentReady
        ? "Soupeř už má flotilu připravenou. Rozmísti svoje lodě."
        : "Rozmísti svoji flotilu. Klikni na políčko; lodě můžeš před umístěním otočit.",
      "waiting",
    );
  } else if (state.phase === "placing") {
    setStatus("Flotila je připravená. Čekáme, až soupeř rozmístí svoje lodě.", "waiting");
  } else if (state.phase === "playing" && state.yourTurn) {
    setStatus("Jsi na tahu. Vyber políčko na soupeřově mapě.");
  } else if (state.phase === "playing") {
    setStatus("Na tahu je " + state.opponent + ". Zatím můžeš sledovat dění na moři.", "waiting");
  } else if (state.winner === state.you) {
    setStatus("Vítězství! Tvoje flotila ovládla celé moře. Skvělá bitva, kapitáne.", "won");
  } else {
    setStatus("Tvoje flotila byla potopena. Příště bude moře tvoje!", "lost");
  }

  drawBoard(elements.ownBoard, "own", state, placing);
  drawBoard(elements.enemyBoard, "enemy", state, false);
}

function setStatus(message, state) {
  elements.gameStatus.textContent = message;
  elements.gameStatus.className = "game-status" + (state ? " " + state : "");
}

function drawBoard(element, kind, state, placing) {
  const ownShips = new Set(state.fleet.flatMap((ship) => ship.cells.map(keyFor)));
  const shots = kind === "own" ? state.incomingShots : state.ownShots;
  const shotMap = new Map(shots.map((shot) => [`${shot.x},${shot.y}`, shot.hit]));
  const active = kind === "own"
    ? placing && !!selectedShip
    : state.phase === "playing" && state.yourTurn && !!state.opponent;
  const fragment = document.createDocumentFragment();

  const corner = document.createElement("span");
  corner.className = "axis-label";
  corner.setAttribute("aria-hidden", "true");
  fragment.append(corner);
  for (let x = 0; x < 10; x += 1) {
    const label = document.createElement("span");
    label.className = "axis-label";
    label.textContent = alphabet[x];
    label.setAttribute("aria-hidden", "true");
    fragment.append(label);
  }

  for (let y = 0; y < 10; y += 1) {
    const rowLabel = document.createElement("span");
    rowLabel.className = "axis-label";
    rowLabel.textContent = String(y + 1);
    rowLabel.setAttribute("aria-hidden", "true");
    fragment.append(rowLabel);
    for (let x = 0; x < 10; x += 1) {
      const cell = document.createElement("button");
      const key = `${x},${y}`;
      const hit = shotMap.get(key);
      cell.type = "button";
      cell.className = "cell";
      cell.setAttribute("aria-label", `${alphabet[x]}${y + 1}${ownShips.has(key) && kind === "own" ? ", loď" : ""}${hit === undefined ? "" : hit ? ", zásah" : ", vedle"}`);
      if (kind === "own" && ownShips.has(key)) cell.classList.add("ship");
      if (hit !== undefined) cell.classList.add(hit ? "hit" : "miss");
      if (active && hit === undefined) {
        cell.dataset.action = kind === "own" ? "place" : "shoot";
        cell.addEventListener("click", () => handleCellClick(kind, x, y));
      } else {
        cell.disabled = true;
      }
      fragment.append(cell);
    }
  }
  element.replaceChildren(fragment);
}

function keyFor(cell) {
  return Array.isArray(cell) ? `${cell[0]},${cell[1]}` : `${cell.x},${cell.y}`;
}

async function handleCellClick(kind, x, y) {
  if (busy || !session) return;
  busy = true;
  try {
    if (kind === "own") {
      await request("/api/place", {
        ...sessionPayload(),
        shipId: selectedShip,
        x,
        y,
        direction: orientation,
      });
    } else {
      await request("/api/shoot", { ...sessionPayload(), x, y });
    }
    await refreshState();
  } catch (error) {
    showToast(error.message);
  } finally {
    busy = false;
  }
}

elements.createTab.addEventListener("click", () => switchTab("create"));
elements.joinTab.addEventListener("click", () => switchTab("join"));
elements.createForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  displayError("");
  try {
    const result = await request("/api/create", { name: elements.createForm.elements.name.value });
    await enterGame(result);
  } catch (error) {
    displayError(error.message);
  }
});
elements.joinForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  displayError("");
  try {
    const result = await request("/api/join", {
      name: elements.joinForm.elements.name.value,
      code: elements.joinForm.elements.code.value,
    });
    await enterGame(result);
  } catch (error) {
    displayError(error.message);
  }
});
elements.rotateButton.addEventListener("click", () => {
  orientation = orientation === "horizontal" ? "vertical" : "horizontal";
  elements.rotateButton.setAttribute(
    "aria-label",
    `Otočit loď, aktuální směr: ${orientation === "horizontal" ? "vodorovně" : "svisle"}`,
  );
});
document.querySelector("#copy-link").addEventListener("click", async () => {
  if (!session) return;
  const invitation = `${window.location.origin}${window.location.pathname}?room=${session.code}`;
  try {
    await navigator.clipboard.writeText(invitation);
    showToast("Odkaz ke hře je zkopírovaný. Pošli ho soupeři!");
  } catch {
    showToast(`Kód místnosti: ${session.code}`);
  }
});
document.querySelector("#leave-game").addEventListener("click", () => {
  sessionStorage.removeItem("lode-session");
  session = null;
  currentState = null;
  showLobby();
});
document.querySelector("#room-code").addEventListener("input", (event) => {
  event.target.value = event.target.value.toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 6);
});

function switchTab(tab) {
  const creating = tab === "create";
  elements.createForm.classList.toggle("hidden", !creating);
  elements.joinForm.classList.toggle("hidden", creating);
  elements.createTab.classList.toggle("active", creating);
  elements.joinTab.classList.toggle("active", !creating);
  elements.createTab.setAttribute("aria-selected", String(creating));
  elements.joinTab.setAttribute("aria-selected", String(!creating));
  displayError("");
}

const inviteCode = new URLSearchParams(window.location.search).get("room");
if (inviteCode && /^[A-Z0-9]{6}$/i.test(inviteCode)) {
  switchTab("join");
  elements.joinForm.elements.code.value = inviteCode.toUpperCase();
}

if (session) {
  elements.lobby.classList.add("hidden");
  elements.game.classList.remove("hidden");
  elements.roomCode.textContent = session.code;
  refreshState().then(() => {
    if (session) pollTimer = setInterval(refreshState, 1200);
  });
}
