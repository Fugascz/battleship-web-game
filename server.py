import json
import secrets
import string
import threading
import uuid
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse


ROOT = Path(__file__).resolve().parent
PUBLIC = ROOT / "public"
BOARD_SIZE = 10
FLEET = (5, 4, 3, 3, 2)
ROOMS = {}
ROOMS_LOCK = threading.Lock()


class GameError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def new_room_code():
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(6))


def valid_coordinate(x, y):
    return (
        isinstance(x, int)
        and not isinstance(x, bool)
        and isinstance(y, int)
        and not isinstance(y, bool)
        and 0 <= x < BOARD_SIZE
        and 0 <= y < BOARD_SIZE
    )


def create_room(name):
    with ROOMS_LOCK:
        code = new_room_code()
        while code in ROOMS:
            code = new_room_code()
        player = {"id": uuid.uuid4().hex, "name": name, "ships": {}, "shots": set()}
        ROOMS[code] = {"players": [player], "turn": None, "winner": None}
    return {"code": code, "playerId": player["id"]}


def join_room(code, name):
    with ROOMS_LOCK:
        room = ROOMS.get(code.upper())
        if room is None:
            raise GameError("Tahle herní místnost neexistuje.", 404)
        if len(room["players"]) >= 2:
            raise GameError("Místnost už je plná.", 409)
        player = {"id": uuid.uuid4().hex, "name": name, "ships": {}, "shots": set()}
        room["players"].append(player)
    return {"code": code.upper(), "playerId": player["id"]}


def get_room_and_player(data):
    code = data.get("code", "")
    player_id = data.get("playerId", "")
    if not isinstance(code, str) or not isinstance(player_id, str):
        raise GameError("Neplatná herní relace.")
    room = ROOMS.get(code.upper())
    if room is None:
        raise GameError("Herní místnost už neexistuje.", 404)
    for index, player in enumerate(room["players"]):
        if secrets.compare_digest(player["id"], player_id):
            return room, index
    raise GameError("Tahle herní relace není platná.", 403)


def board_cells(ships):
    return {cell for cells in ships.values() for cell in cells}


def game_phase(room):
    if room["winner"] is not None:
        return "finished"
    if len(room["players"]) < 2:
        return "waiting"
    if any(len(player["ships"]) != len(FLEET) for player in room["players"]):
        return "placing"
    return "playing"


def room_state(room, player_index, code):
    player = room["players"][player_index]
    opponent = room["players"][1 - player_index] if len(room["players"]) == 2 else None
    own_cells = board_cells(player["ships"])
    opponent_cells = board_cells(opponent["ships"]) if opponent else set()
    opponent_shots = opponent["shots"] if opponent else set()
    phase = game_phase(room)

    return {
        "code": code,
        "phase": phase,
        "you": player["name"],
        "opponent": opponent["name"] if opponent else None,
        "youReady": len(player["ships"]) == len(FLEET),
        "opponentReady": bool(opponent and len(opponent["ships"]) == len(FLEET)),
        "fleet": [
            {"id": str(index), "length": length, "cells": player["ships"].get(str(index), [])}
            for index, length in enumerate(FLEET, start=1)
        ],
        "ownShots": [
            {"x": x, "y": y, "hit": (x, y) in opponent_cells}
            for x, y in sorted(player["shots"])
        ],
        "incomingShots": [
            {"x": x, "y": y, "hit": (x, y) in own_cells}
            for x, y in sorted(opponent_shots)
        ],
        "ownRemaining": len(own_cells - opponent_shots),
        "opponentRemaining": len(opponent_cells - player["shots"]),
        "yourTurn": phase == "playing" and room["turn"] == player_index,
        "winner": (
            room["players"][room["winner"]]["name"]
            if room["winner"] is not None
            else None
        ),
    }


def place_ship(data):
    room, player_index = get_room_and_player(data)
    if len(room["players"]) < 2:
        raise GameError("Počkej, až se připojí druhý hráč.", 409)
    player = room["players"][player_index]
    if game_phase(room) != "placing":
        raise GameError("Rozestavění lodí už skončilo.", 409)

    ship_id = data.get("shipId")
    if not isinstance(ship_id, str) or ship_id not in {str(index) for index in range(1, len(FLEET) + 1)}:
        raise GameError("Vybraná loď není platná.")
    ship_index = int(ship_id) - 1
    if not 0 <= ship_index < len(FLEET):
        raise GameError("Vybraná loď není platná.")
    if ship_id in player["ships"]:
        raise GameError("Tahle loď už je umístěná.")

    x, y = data.get("x"), data.get("y")
    direction = data.get("direction")
    if not valid_coordinate(x, y) or direction not in ("horizontal", "vertical"):
        raise GameError("Souřadnice nebo směr lodi nejsou platné.")
    length = FLEET[ship_index]
    cells = [
        (x + offset, y) if direction == "horizontal" else (x, y + offset)
        for offset in range(length)
    ]
    if any(not valid_coordinate(cell_x, cell_y) for cell_x, cell_y in cells):
        raise GameError("Loď se nevejde na herní plochu.")
    if board_cells(player["ships"]).intersection(cells):
        raise GameError("Lodě se nesmějí překrývat.")

    player["ships"][ship_id] = cells
    if all(len(candidate["ships"]) == len(FLEET) for candidate in room["players"]):
        room["turn"] = 0
    return room_state(room, player_index, data["code"].upper())


def fire_shot(data):
    room, player_index = get_room_and_player(data)
    if game_phase(room) != "playing":
        raise GameError("Hra ještě nezačala.", 409)
    if room["turn"] != player_index:
        raise GameError("Teď je na tahu soupeř.", 409)
    x, y = data.get("x"), data.get("y")
    if not valid_coordinate(x, y):
        raise GameError("Souřadnice střely nejsou platné.")

    player = room["players"][player_index]
    opponent = room["players"][1 - player_index]
    coordinate = (x, y)
    if coordinate in player["shots"]:
        raise GameError("Na tohle políčko už jsi střílel/a.")
    player["shots"].add(coordinate)

    if not board_cells(opponent["ships"]) - player["shots"]:
        room["winner"] = player_index
        room["turn"] = None
    else:
        room["turn"] = 1 - player_index
    return room_state(room, player_index, data["code"].upper())


class GameRequestHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(PUBLIC), **kwargs)

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_GET(self):
        if urlparse(self.path).path == "/api/health":
            self.send_json(200, {"ok": True})
            return
        if urlparse(self.path).path.startswith("/api/"):
            self.send_json(404, {"error": "Tahle adresa API neexistuje."})
            return
        if urlparse(self.path).path == "/":
            self.path = "/index.html"
        super().do_GET()

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            data = self.read_json()
            if path == "/api/create":
                result = create_room(self.valid_name(data.get("name")))
                self.send_json(201, result)
            elif path == "/api/join":
                code = data.get("code")
                if not isinstance(code, str) or len(code.strip()) != 6:
                    raise GameError("Kód místnosti musí mít 6 znaků.")
                result = join_room(code.strip().upper(), self.valid_name(data.get("name")))
                self.send_json(200, result)
            elif path == "/api/state":
                with ROOMS_LOCK:
                    room, index = get_room_and_player(data)
                    result = room_state(room, index, data["code"].upper())
                self.send_json(200, result)
            elif path == "/api/place":
                with ROOMS_LOCK:
                    result = place_ship(data)
                self.send_json(200, result)
            elif path == "/api/shoot":
                with ROOMS_LOCK:
                    result = fire_shot(data)
                self.send_json(200, result)
            else:
                self.send_json(404, {"error": "Tahle adresa API neexistuje."})
        except GameError as error:
            self.send_json(error.status, {"error": str(error)})
        except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
            self.send_json(400, {"error": "Požadavek neobsahuje platná data."})

    def read_json(self):
        content_length = int(self.headers.get("Content-Length", "0"))
        if content_length <= 0 or content_length > 16_384:
            raise GameError("Požadavek je prázdný nebo příliš velký.")
        data = json.loads(self.rfile.read(content_length).decode("utf-8"))
        if not isinstance(data, dict):
            raise GameError("Požadavek musí obsahovat objekt JSON.")
        return data

    @staticmethod
    def valid_name(name):
        if not isinstance(name, str) or not name.strip():
            raise GameError("Zadej prosím svoje jméno.")
        name = name.strip()
        if len(name) > 24:
            raise GameError("Jméno může mít nejvýš 24 znaků.")
        return name

    def send_json(self, status, data):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format_string, *args):
        print("%s - %s" % (self.address_string(), format_string % args))


def main():
    from argparse import ArgumentParser

    parser = ArgumentParser(description="Spustí webovou hru Lodě.")
    parser.add_argument("--host", default="0.0.0.0", help="Síťové rozhraní (výchozí: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=8000, help="Port serveru (výchozí: 8000)")
    args = parser.parse_args()

    server = ThreadingHTTPServer((args.host, args.port), GameRequestHandler)
    print("Lodě běží na http://localhost:%s" % args.port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer se vypíná.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
