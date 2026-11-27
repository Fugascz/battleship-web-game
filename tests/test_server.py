import json
import threading
import unittest
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import server


class GameServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.GameRequestHandler)
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = "http://127.0.0.1:%s" % cls.httpd.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.thread.join()

    def setUp(self):
        with server.ROOMS_LOCK:
            server.ROOMS.clear()

    def post(self, path, data, expected_status=200):
        request = Request(
            self.base_url + path,
            data=json.dumps(data).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            response = urlopen(request)
        except HTTPError as error:
            response = error
        with response:
            result = json.loads(response.read().decode("utf-8"))
            self.assertEqual(response.status, expected_status, result)
            return result

    def create_players(self):
        first = self.post("/api/create", {"name": "Kapitán"}, 201)
        second = self.post(
            "/api/join", {"name": "Admirál", "code": first["code"]}
        )
        return first, second

    def place_fleet(self, player):
        state = self.post(
            "/api/state", {"code": player["code"], "playerId": player["playerId"]}
        )
        already_placed = {ship["id"] for ship in state["fleet"] if ship["cells"]}
        for index, length in enumerate(server.FLEET, start=1):
            if str(index) in already_placed:
                continue
            self.post(
                "/api/place",
                {
                    "code": player["code"],
                    "playerId": player["playerId"],
                    "shipId": str(index),
                    "x": 0,
                    "y": index - 1,
                    "direction": "horizontal",
                },
            )

    def test_room_setup_and_private_state(self):
        first, second = self.create_players()
        self.place_fleet(first)
        self.place_fleet(second)

        first_state = self.post(
            "/api/state", {"code": first["code"], "playerId": first["playerId"]}
        )
        second_state = self.post(
            "/api/state", {"code": second["code"], "playerId": second["playerId"]}
        )
        self.assertEqual(first_state["phase"], "playing")
        self.assertTrue(first_state["yourTurn"])
        self.assertFalse(second_state["yourTurn"])
        self.assertEqual(len(first_state["fleet"]), len(server.FLEET))
        self.assertEqual(len(first_state["fleet"][0]["cells"]), server.FLEET[0])
        self.assertEqual(len(second_state["fleet"][0]["cells"]), server.FLEET[0])
        self.assertNotIn("opponentFleet", first_state)

    def test_shots_alternate_and_game_ends_when_fleet_sinks(self):
        first, second = self.create_players()
        self.place_fleet(first)
        self.place_fleet(second)

        shot = self.post(
            "/api/shoot",
            {"code": first["code"], "playerId": first["playerId"], "x": 0, "y": 0},
        )
        self.assertEqual(shot["opponentRemaining"], sum(server.FLEET) - 1)
        self.post(
            "/api/shoot",
            {"code": first["code"], "playerId": first["playerId"], "x": 0, "y": 1},
            409,
        )

        opponent_miss_count = 0
        for x, y in [
            (x, y)
            for y, length in enumerate(server.FLEET)
            for x in range(length)
            if (x, y) != (0, 0)
        ]:
            state = self.post(
                "/api/state", {"code": first["code"], "playerId": first["playerId"]}
            )
            if not state["yourTurn"]:
                self.post(
                    "/api/shoot",
                    {
                        "code": second["code"],
                        "playerId": second["playerId"],
                        "x": opponent_miss_count % 10,
                        "y": 9 - opponent_miss_count // 10,
                    },
                )
                opponent_miss_count += 1
            result = self.post(
                "/api/shoot",
                {"code": first["code"], "playerId": first["playerId"], "x": x, "y": y},
            )

        self.assertEqual(result["phase"], "finished")
        self.assertEqual(result["winner"], "Kapitán")
        self.assertEqual(result["opponentRemaining"], 0)

    def test_rejects_overlapping_ships_and_repeated_shots(self):
        first, second = self.create_players()
        self.post(
            "/api/place",
            {
                "code": first["code"],
                "playerId": first["playerId"],
                "shipId": "1",
                "x": 0,
                "y": 0,
                "direction": "horizontal",
            },
        )
        self.post(
            "/api/place",
            {
                "code": first["code"],
                "playerId": first["playerId"],
                "shipId": "2",
                "x": 0,
                "y": 0,
                "direction": "vertical",
            },
            400,
        )
        for player in (first, second):
            self.place_fleet(player)
        shot = {
            "code": first["code"],
            "playerId": first["playerId"],
            "x": 9,
            "y": 9,
        }
        self.post("/api/shoot", shot)
        self.post("/api/shoot", {**shot, "x": 8}, 409)
        self.post(
            "/api/shoot",
            {
                "code": second["code"],
                "playerId": second["playerId"],
                "x": 9,
                "y": 8,
            },
        )
        self.post("/api/shoot", shot, 400)

    def test_invite_code_and_player_identity_are_checked(self):
        self.post("/api/join", {"name": "Někdo", "code": "ZZZZZZ"}, 404)
        first = self.post("/api/create", {"name": "Kapitán"}, 201)
        self.post("/api/state", {"code": first["code"], "playerId": "forged"}, 403)
        self.post("/api/join", {"name": "Admirál", "code": first["code"]})
        self.post("/api/join", {"name": "Třetí", "code": first["code"]}, 409)


if __name__ == "__main__":
    unittest.main()
