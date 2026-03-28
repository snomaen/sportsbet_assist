# Unit tests for models

import unittest

from src.models.basketball import BasketballPredictor
from src.models.ensemble import EnsemblePredictor
from src.models.football import FootballPredictor
from src.models.handball import HandballPredictor
from src.models.tennis import TennisPredictor


class TestModels(unittest.TestCase):
    def test_football_predictor(self):
        predictor = FootballPredictor()
        probs = predictor.predict_match("Arsenal", "Chelsea", [])
        self.assertEqual(len(probs), 3)
        self.assertAlmostEqual(sum(probs), 1.0, places=4)
        self.assertTrue(all(0 <= p <= 1 for p in probs))

    def test_tennis_predictor(self):
        predictor = TennisPredictor()
        probs = predictor.predict_match("Player1", "Player2", "hard", [])
        self.assertEqual(len(probs), 2)
        self.assertAlmostEqual(sum(probs), 1.0, places=4)
        self.assertTrue(all(0 <= p <= 1 for p in probs))

    def test_basketball_predictor(self):
        predictor = BasketballPredictor()
        probs = predictor.predict_match("Team1", "Team2", [])
        self.assertEqual(len(probs), 2)
        self.assertAlmostEqual(sum(probs), 1.0, places=4)
        self.assertTrue(all(0 <= p <= 1 for p in probs))

    def test_basketball_spread_probability(self):
        predictor = BasketballPredictor()
        probability = predictor.spread_cover_probability(
            "Team1",
            "Team2",
            -4.5,
            "home",
            {
                "scoring_edge": 0.20,
                "form_edge": 0.10,
                "rest_edge": 0.05,
            },
        )
        self.assertGreater(probability, 0.5)
        self.assertLess(probability, 1.0)

    def test_ensemble(self):
        ensemble = EnsemblePredictor(
            FootballPredictor(),
            TennisPredictor(),
            BasketballPredictor(),
            HandballPredictor(),
        )
        probs = ensemble.predict("football", "A", "B", features=[])
        self.assertIsNotNone(probs)
        self.assertEqual(len(probs), 3)

    def test_handball_predictor(self):
        predictor = HandballPredictor()
        probs = predictor.predict_match("Team1", "Team2", {})
        self.assertEqual(len(probs), 2)
        self.assertAlmostEqual(sum(probs), 1.0, places=4)
        self.assertTrue(all(0 <= p <= 1 for p in probs))

    def test_football_handicap_probabilities(self):
        predictor = FootballPredictor()
        probs = predictor.handicap_probabilities("Arsenal", "Chelsea", {})
        self.assertAlmostEqual(sum(probs.values()), 1.0, places=4)
        self.assertIn("home_by_1", probs)
        self.assertIn("away_by_2_plus", probs)


if __name__ == "__main__":
    unittest.main()
