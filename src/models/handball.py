# Handball prediction model using simple strength and scoring heuristics.

import numpy as np


class HandballPredictor:
    def __init__(self):
        self.team_ratings = {}
        self.base_rating = 100.0
        self.home_edge = 4.0

    def _feature_probability(self, features):
        if not isinstance(features, dict):
            return 0.5

        market_bias = features.get("market_home_prob", 0.5) - 0.5
        rank_edge = features.get("rank_edge", 0.0)
        form_edge = features.get("form_edge", 0.0)
        scoring_edge = features.get("scoring_edge", 0.0)
        rest_edge = features.get("rest_edge", 0.0)

        probability = 0.50 + (0.34 * market_bias) + (0.16 * rank_edge)
        probability += (0.18 * form_edge) + (0.20 * scoring_edge) + (0.08 * rest_edge)
        return float(np.clip(probability, 0.0, 1.0))

    def predict_match(self, team1, team2, features):
        rating1 = self.team_ratings.get(team1, self.base_rating) + self.home_edge
        rating2 = self.team_ratings.get(team2, self.base_rating)

        diff = rating1 - rating2
        rating_prob = 1 / (1 + np.exp(-diff / 10))
        model_prob = self._feature_probability(features)
        final_prob1 = (0.58 * rating_prob) + (0.42 * model_prob)
        final_prob1 = float(np.clip(final_prob1, 0.0, 1.0))
        return final_prob1, 1 - final_prob1
