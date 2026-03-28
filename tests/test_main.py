# Unit tests for the main betting assistant flow

import os
import unittest

from src.main import BettingAssistant


class TestBettingAssistant(unittest.TestCase):
    def test_tennis_key_auto_adds_atp_to_sports(self):
        previous_sports = os.environ.get("SPORTS_TO_CHECK")
        previous_tennis = os.environ.get("TENNIS_API_KEY")
        try:
            os.environ["SPORTS_TO_CHECK"] = "EPL,NBA"
            os.environ["TENNIS_API_KEY"] = "tennis-key"
            assistant = BettingAssistant()
            self.assertIn("ATP", assistant.sports)
        finally:
            if previous_sports is None:
                os.environ.pop("SPORTS_TO_CHECK", None)
            else:
                os.environ["SPORTS_TO_CHECK"] = previous_sports
            if previous_tennis is None:
                os.environ.pop("TENNIS_API_KEY", None)
            else:
                os.environ["TENNIS_API_KEY"] = previous_tennis

    def test_evaluate_match_returns_recommendation_for_positive_edge(self):
        assistant = BettingAssistant()

        class StubPredictor:
            def predict(self, sport, home, away, *, features=None, surface="hard"):
                return (0.65, 0.2, 0.15)

        assistant.predictor = StubPredictor()
        recommendation = assistant.evaluate_match(
            "SOCCER",
            {
                "home_team": "Arsenal",
                "away_team": "Chelsea",
                "commence_time": "2026-03-27T12:00:00Z",
                "odds": {"home": 2.1},
            },
        )

        self.assertIsNotNone(recommendation)
        self.assertEqual(recommendation["bet_type"], "home")
        self.assertGreater(recommendation["ev"], 0.08)

    def test_preview_summary_has_no_side_effects(self):
        assistant = BettingAssistant()

        class StubPredictor:
            def predict(self, sport, home, away, *, features=None, surface="hard"):
                return (0.65, 0.2, 0.15)

        class StubOddsAPI:
            last_status_code = None

            def get_odds(self, sport):
                return [
                    {
                        "home_team": "Arsenal",
                        "away_team": "Chelsea",
                        "commence_time": "2026-03-27T12:00:00Z",
                        "odds": {"home": 2.1},
                    }
                ]

        assistant.predictor = StubPredictor()
        assistant.odds_api = StubOddsAPI()
        starting_bankroll = assistant.bankroll
        summary = assistant.run_cycle_with_summary(preview_only=True)

        self.assertEqual(
            len(summary["recommendations"]),
            len(assistant.sports),
        )
        self.assertEqual(summary["sports_with_no_odds"], [])
        self.assertEqual(summary["processed_events"], len(assistant.sports))
        self.assertEqual(summary["sport_stats"]["EPL"]["processed_events"], 1)
        self.assertEqual(assistant.daily_bets, 0)
        self.assertEqual(assistant.bankroll, starting_bankroll)

    def test_rejection_reasons_are_reported_for_unsupported_market(self):
        assistant = BettingAssistant()

        class StubPredictor:
            def predict(self, sport, home, away, *, features=None, surface="hard"):
                return (0.55, 0.25, 0.20)

        assistant.predictor = StubPredictor()
        details = assistant.evaluate_match_details(
            "NBA",
            {
                "home_team": "Pacers",
                "away_team": "Clippers",
                "commence_time": "2026-03-27T12:00:00Z",
                "markets": [
                    {
                        "market_type": "asian_spread",
                        "side": "home",
                        "line": -0.5,
                        "odds": 1.9,
                        "label": "home -0.5",
                    }
                ],
            },
        )

        self.assertIsNone(details["recommendation"])
        self.assertIn("no supported markets found", details["rejections"])

    def test_filters_unmodeled_football_asian_lines_before_evaluation(self):
        assistant = BettingAssistant()

        candidates = assistant._candidate_markets(
            "EPL",
            {
                "markets": [
                    {
                        "market_type": "asian_spread",
                        "side": "home",
                        "line": -0.5,
                        "odds": 1.95,
                        "label": "home -0.5",
                    },
                    {
                        "market_type": "asian_spread",
                        "side": "away",
                        "line": 1.0,
                        "odds": 1.90,
                        "label": "away +1.0",
                    },
                ]
            },
        )

        self.assertEqual(len(candidates), 2)
        self.assertEqual(candidates[1]["label"], "away +1.0")
        self.assertEqual(candidates[0]["label"], "home -0.5")

    def test_draw_no_bet_uses_push_probability(self):
        assistant = BettingAssistant()

        class StubPredictor:
            football = None

            def predict(self, sport, home, away, *, features=None, surface="hard"):
                return (0.50, 0.30, 0.20)

        assistant.predictor = StubPredictor()
        details = assistant.evaluate_match_details(
            "EPL",
            {
                "home_team": "Arsenal",
                "away_team": "Chelsea",
                "commence_time": "2026-03-27T12:00:00Z",
                "markets": [
                    {
                        "market_type": "asian_spread",
                        "side": "home",
                        "line": 0.0,
                        "odds": 2.10,
                        "label": "home 0.0",
                    }
                ],
            },
        )

        self.assertIsNotNone(details["recommendation"])
        self.assertAlmostEqual(details["recommendation"]["push_prob"], 0.30, places=2)
        self.assertGreater(details["recommendation"]["ev"], 0.08)

    def test_odds_above_sport_max_are_rejected(self):
        assistant = BettingAssistant()

        class StubPredictor:
            def predict(self, sport, home, away, *, features=None, surface="hard"):
                return (0.60, 0.25, 0.15)

        assistant.predictor = StubPredictor()
        details = assistant.evaluate_match_details(
            "NBA",
            {
                "home_team": "Pacers",
                "away_team": "Clippers",
                "commence_time": "2026-03-27T12:00:00Z",
                "markets": [
                    {
                        "market_type": "winner",
                        "side": "home",
                        "odds": 8.0,
                        "label": "home winner",
                    }
                ],
            },
        )

        self.assertIsNone(details["recommendation"])
        self.assertIn("home winner: odds above sport max", details["rejections"])

    def test_per_sport_min_edge_applies_to_basketball(self):
        assistant = BettingAssistant()
        assistant.min_edge_by_sport["basketball"] = 0.20

        class StubPredictor:
            def predict(self, sport, home, away, *, features=None, surface="hard"):
                return (0.52, 0.48)

        assistant.predictor = StubPredictor()
        details = assistant.evaluate_match_details(
            "NBA",
            {
                "home_team": "Pacers",
                "away_team": "Clippers",
                "commence_time": "2026-03-27T12:00:00Z",
                "markets": [
                    {
                        "market_type": "winner",
                        "side": "home",
                        "odds": 2.2,
                        "label": "home winner",
                    }
                ],
            },
        )

        self.assertIsNone(details["recommendation"])
        self.assertIn("home winner: edge below threshold", details["rejections"])

    def test_longshot_warning_is_added(self):
        assistant = BettingAssistant()

        class StubPredictor:
            def predict(self, sport, home, away, *, features=None, surface="hard"):
                return (0.60, 0.40)

        assistant.predictor = StubPredictor()
        details = assistant.evaluate_match_details(
            "NBA",
            {
                "home_team": "Pacers",
                "away_team": "Clippers",
                "commence_time": "2026-03-27T12:00:00Z",
                "markets": [
                    {
                        "market_type": "winner",
                        "side": "home",
                        "odds": 3.2,
                        "label": "home winner",
                    }
                ],
            },
        )

        self.assertIsNotNone(details["recommendation"])
        self.assertIn("longshot", details["recommendation"]["warning_flags"])


if __name__ == "__main__":
    unittest.main()
