# Basketball prediction model using efficiency ratings and optional LightGBM.

import numpy as np
import lightgbm as lgb


class BasketballPredictor:
    def __init__(self):
        self.efficiency_ratings = {}
        self.lgb_model = None
        self.base_rating = 100.0
        self.home_edge = 2.5

    def update_efficiency(self, team1, team2, score1, score2):
        margin = score1 - score2
        pace = max(score1 + score2, 1)
        rating1 = self.efficiency_ratings.get(team1, self.base_rating)
        rating2 = self.efficiency_ratings.get(team2, self.base_rating)

        adjustment = (margin / pace) * 25
        self.efficiency_ratings[team1] = rating1 + adjustment
        self.efficiency_ratings[team2] = rating2 - adjustment

    def _feature_probability(self, features):
        heuristic_probability = self._heuristic_feature_probability(features)
        if self.lgb_model is None:
            return heuristic_probability

        feature_rows = self._prepare_feature_rows(features)
        if feature_rows is None:
            return heuristic_probability

        probabilities = self.lgb_model.predict_proba(feature_rows)[0]
        if len(probabilities) < 2:
            return heuristic_probability
        return float(np.clip(probabilities[0], 0.0, 1.0))

    def _heuristic_feature_probability(self, features):
        if not isinstance(features, dict):
            return None

        market_bias = features.get("market_home_prob", 0.5) - 0.5
        rank_edge = features.get("rank_edge", 0.0)
        form_edge = features.get("form_edge", 0.0)
        scoring_edge = features.get("scoring_edge", 0.0)
        rest_edge = features.get("rest_edge", 0.0)

        probability = 0.50 + (0.30 * market_bias) + (0.14 * rank_edge)
        probability += (0.18 * form_edge) + (0.16 * scoring_edge) + (0.08 * rest_edge)
        return float(np.clip(probability, 0.0, 1.0))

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

    def predict_match(self, team1, team2, features):
        diff = self.expected_margin(team1, team2, features)
        rating_prob = 1 / (1 + np.exp(-diff / 8))
        model_prob = self._feature_probability(features)

        if model_prob is None:
            final_prob1 = rating_prob
        else:
            final_prob1 = (0.6 * rating_prob) + (0.4 * model_prob)

        final_prob1 = float(np.clip(final_prob1, 0.0, 1.0))
        return final_prob1, 1 - final_prob1

    def expected_margin(self, team1, team2, features):
        rating1 = self.efficiency_ratings.get(team1, self.base_rating) + self.home_edge
        rating2 = self.efficiency_ratings.get(team2, self.base_rating)
        diff = rating1 - rating2

        if isinstance(features, dict):
            diff += 8.0 * float(features.get("scoring_edge", 0.0))
            diff += 4.0 * float(features.get("form_edge", 0.0))
            diff += 2.0 * float(features.get("rest_edge", 0.0))
        return float(diff)

    def spread_cover_probability(self, team1, team2, line, side, features):
        expected_margin = self.expected_margin(team1, team2, features)
        adjusted_margin = expected_margin - float(line or 0.0)
        if str(side or "").lower() == "away":
            adjusted_margin = -expected_margin - float(line or 0.0)
        probability = 1 / (1 + np.exp(-adjusted_margin / 9.0))
        return float(np.clip(probability, 0.0, 1.0))

    def train_lgb(self, X, y):
        self.lgb_model = lgb.LGBMClassifier()
        self.lgb_model.fit(X, y)
