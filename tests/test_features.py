# Unit tests for feature engineering

import unittest

from src.features.match_features import MatchFeatureBuilder


class TestMatchFeatureBuilder(unittest.TestCase):
    def test_build_extracts_structured_features(self):
        features = MatchFeatureBuilder.build(
            "TENNIS",
            {
                "home_team": "Player A",
                "away_team": "Player B",
                "surface": "clay",
                "home_rank": 5,
                "away_rank": 18,
                "home_form": "WWWLW",
                "away_form": "LLWLW",
                "home_rest_days": 3,
                "away_rest_days": 1,
                "odds": {"home": 1.8, "away": 2.2},
            },
        )

        self.assertGreater(features["market_home_prob"], 0.5)
        self.assertGreater(features["rank_edge"], 0.0)
        self.assertGreater(features["form_edge"], 0.0)
        self.assertGreater(features["rest_edge"], 0.0)
        self.assertEqual(features["surface_code"], 1.0)

    def test_to_vector_is_stable(self):
        features = {
            "market_home_prob": 0.6,
            "market_away_prob": 0.4,
            "market_overround": 0.05,
            "rank_edge": 0.1,
            "form_edge": 0.2,
            "scoring_edge": 0.3,
            "rest_edge": 0.4,
            "name_edge": 0.0,
            "surface_code": 2.0,
        }

        vector = MatchFeatureBuilder.to_vector(features)
        self.assertEqual(len(vector), len(MatchFeatureBuilder.FEATURE_ORDER))
        self.assertEqual(vector[0], 0.6)
        self.assertEqual(vector[-1], 2.0)


if __name__ == "__main__":
    unittest.main()
