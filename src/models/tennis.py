# Tennis prediction model using surface-aware Elo and optional logistic regression.

import numpy as np
from sklearn.linear_model import LogisticRegression


class TennisPredictor:
    def __init__(self):
        self.elo_ratings = {}
        self.surface_factors = {"hard": 1.0, "clay": 0.92, "grass": 1.08}
        self.lr_model = None
        self.base_rating = 1500

    def _normalize_surface(self, surface):
        normalized = str(surface or "hard").strip().lower()
        return normalized if normalized in self.surface_factors else "hard"

    def _get_rating(self, player, surface):
        player_ratings = self.elo_ratings.get(player, {})
        return player_ratings.get(surface, player_ratings.get("overall", self.base_rating))

    def update_elo(self, player1, player2, winner, surface, k=32):
        surface = self._normalize_surface(surface)
        rating1 = self._get_rating(player1, surface)
        rating2 = self._get_rating(player2, surface)

        expected1 = 1 / (1 + 10 ** ((rating2 - rating1) / 400))
        result = 1 if winner == player1 else 0

        new_rating1 = rating1 + k * (result - expected1)
        new_rating2 = rating2 + k * ((1 - result) - (1 - expected1))

        self.elo_ratings.setdefault(player1, {})
        self.elo_ratings.setdefault(player2, {})
        self.elo_ratings[player1][surface] = new_rating1
        self.elo_ratings[player2][surface] = new_rating2
        self.elo_ratings[player1]["overall"] = self.elo_ratings[player1].get(
            "overall", self.base_rating
        ) + k * 0.5 * (result - expected1)
        self.elo_ratings[player2]["overall"] = self.elo_ratings[player2].get(
            "overall", self.base_rating
        ) + k * 0.5 * ((1 - result) - (1 - expected1))

    def _surface_elo_probability(self, player1, player2, surface):
        surface = self._normalize_surface(surface)
        rating1 = self._get_rating(player1, surface) * self.surface_factors[surface]
        rating2 = self._get_rating(player2, surface) * self.surface_factors[surface]
        return 1 / (1 + 10 ** ((rating2 - rating1) / 400))

    def _feature_probability(self, features):
        heuristic_probability = self._heuristic_feature_probability(features)
        if self.lr_model is None:
            return heuristic_probability

        feature_rows = self._prepare_feature_rows(features)
        if feature_rows is None:
            return heuristic_probability

        probability = float(self.lr_model.predict_proba(feature_rows)[0][1])
        return min(max(probability, 0.0), 1.0)

    def _heuristic_feature_probability(self, features):
        if not isinstance(features, dict):
            return 0.5

        market_bias = features.get("market_home_prob", 0.5) - 0.5
        rank_edge = features.get("rank_edge", 0.0)
        form_edge = features.get("form_edge", 0.0)
        rest_edge = features.get("rest_edge", 0.0)
        surface_bonus = 0.02 if features.get("surface_code", 0.0) == 2.0 else 0.0

        probability = 0.50 + (0.32 * market_bias) + (0.18 * rank_edge)
        probability += (0.14 * form_edge) + (0.08 * rest_edge) + surface_bonus
        return min(max(probability, 0.0), 1.0)

    def _prepare_feature_rows(self, features):
        if not features:
            return None
        if isinstance(features, dict):
            ordered = [
                features.get("market_home_prob", 0.5),
                features.get("market_away_prob", 0.5),
                features.get("market_overround", 0.0),
                features.get("rank_edge", 0.0),
                features.get("form_edge", 0.0),
                features.get("scoring_edge", 0.0),
                features.get("rest_edge", 0.0),
                features.get("name_edge", 0.0),
                features.get("surface_code", 0.0),
            ]
            return [ordered]

        feature_array = np.asarray(features, dtype=float)
        if feature_array.ndim == 1:
            return [feature_array.tolist()]
        return feature_array

    def predict_match(self, player1, player2, surface, features):
        elo_prob = self._surface_elo_probability(player1, player2, surface)
        model_prob = self._feature_probability(features)
        final_prob1 = (0.75 * elo_prob) + (0.25 * model_prob)
        final_prob1 = min(max(final_prob1, 0.0), 1.0)
        return final_prob1, 1 - final_prob1

    def train_lr(self, X, y):
        self.lr_model = LogisticRegression(max_iter=1000)
        self.lr_model.fit(X, y)
