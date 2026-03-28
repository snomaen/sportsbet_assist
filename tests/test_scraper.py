# Unit tests for SportsGameOdds normalization.

import unittest

from src.scrapers.sportybet import OddsAPI


class TestOddsAPI(unittest.TestCase):
    def test_normalize_event_supports_dict_teams_and_odds(self):
        api = OddsAPI(api_key="test")
        event = {
            "eventID": "event-1",
            "leagueID": "NBA",
            "teams": {
                "home": {"names": {"long": "Indiana Pacers"}},
                "away": {"names": {"long": "Los Angeles Clippers"}},
            },
            "status": {"startsAt": "2026-03-27T23:00:00.000Z"},
            "odds": {
                "points-home-game-ml-home": {
                    "betTypeID": "ml",
                    "sideID": "home",
                    "bookOdds": "+250",
                },
                "points-away-game-ml-away": {
                    "betTypeID": "ml",
                    "sideID": "away",
                    "bookOdds": "-320",
                },
            },
        }

        normalized = api._normalize_event("NBA", event)

        self.assertEqual(normalized["home_team"], "Indiana Pacers")
        self.assertEqual(normalized["away_team"], "Los Angeles Clippers")
        self.assertEqual(normalized["commence_time"], "2026-03-27T23:00:00.000Z")
        self.assertEqual(normalized["odds"]["home"], 3.5)
        self.assertAlmostEqual(normalized["odds"]["away"], 1.3125)
        self.assertTrue(
            any(market["market_type"] == "winner" for market in normalized["markets"])
        )

    def test_normalize_event_extracts_supported_spread_market(self):
        api = OddsAPI(api_key="test")
        event = {
            "eventID": "event-2",
            "leagueID": "EPL",
            "teams": {
                "home": {"names": {"long": "Burnley"}},
                "away": {"names": {"long": "Brighton"}},
            },
            "status": {"startsAt": "2026-03-27T23:00:00.000Z"},
            "odds": {
                "full-home-spread": {
                    "betTypeID": "sp",
                    "sideID": "home",
                    "marketName": "Spread (Full Match)",
                    "bookOdds": "-120",
                    "bookSpread": "-0.5",
                }
            },
        }

        normalized = api._normalize_event("EPL", event)

        self.assertEqual(len(normalized["markets"]), 1)
        self.assertEqual(normalized["markets"][0]["market_type"], "asian_spread")
        self.assertEqual(normalized["markets"][0]["side"], "home")
        self.assertEqual(normalized["markets"][0]["line"], -0.5)


if __name__ == "__main__":
    unittest.main()
