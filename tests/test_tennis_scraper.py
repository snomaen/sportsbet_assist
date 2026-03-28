# Unit tests for API Tennis normalization.

import unittest

from src.scrapers.tennis_api import TennisAPI


class StubResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


class StubSession:
    def __init__(self, responses):
        self.responses = responses

    def get(self, url, params=None, timeout=30):
        method = params.get("method")
        payload = self.responses[method]
        return StubResponse(payload)


class TestTennisAPI(unittest.TestCase):
    def test_get_odds_normalizes_atp_fixture_and_winner_market(self):
        session = StubSession(
            {
                "get_events": {
                    "success": 1,
                    "result": [{"event_type_key": "265", "event_type_type": "Atp Singles"}],
                },
                "get_fixtures": {
                    "success": 1,
                    "result": [
                        {
                            "event_key": "12114593",
                            "event_date": "2026-03-27",
                            "event_time": "10:30",
                            "event_first_player": "T. Gentzsch",
                            "event_second_player": "F. Romano",
                            "event_status": "",
                            "event_live": "0",
                            "tournament_name": "Split",
                        }
                    ],
                },
                "get_odds": {
                    "success": 1,
                    "result": {
                        "12114593": {
                            "Home/Away": {
                                "Home": {"bet365": "1.53", "Pncl": "1.56"},
                                "Away": {"bet365": "2.37", "Pncl": "2.54"},
                            }
                        }
                    },
                },
            }
        )
        api = TennisAPI(api_key="test", session=session)

        matches = api.get_odds("ATP")

        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["home_team"], "T. Gentzsch")
        self.assertEqual(matches[0]["away_team"], "F. Romano")
        self.assertEqual(matches[0]["odds"]["home"], 1.56)
        self.assertEqual(matches[0]["odds"]["away"], 2.54)
        self.assertEqual(matches[0]["markets"][0]["market_type"], "winner")
        self.assertEqual(matches[0]["sport"], "ATP")


if __name__ == "__main__":
    unittest.main()
