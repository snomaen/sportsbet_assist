# Football prediction model using Poisson scoring rates, Elo, and optional LightGBM.

import numpy as np
from scipy.stats import poisson
import lightgbm as lgb


class FootballPredictor:
    def __init__(self):
        self.elo_ratings = {}
        self.lgb_model = None
        self.base_rating = 1500
        self.home_advantage = 55

    def update_elo(self, team1, team2, score1, score2, k=32):
        rating1 = self.elo_ratings.get(team1, self.base_rating)
        rating2 = self.elo_ratings.get(team2, self.base_rating)

        expected1 = 1 / (1 + 10 ** ((rating2 - rating1) / 400))
        expected2 = 1 - expected1

        if score1 > score2:
            result = 1
        elif score1 < score2:
            result = 0
        else:
            result = 0.5

        self.elo_ratings[team1] = rating1 + k * (result - expected1)
        self.elo_ratings[team2] = rating2 + k * ((1 - result) - expected2)

    def poisson_probability(self, lambda_home, lambda_away):
        max_goals = 10
        home_win = 0.0
        draw = 0.0
        away_win = 0.0

        for home_goals in range(max_goals + 1):
            for away_goals in range(max_goals + 1):
                score_prob = poisson.pmf(home_goals, lambda_home) * poisson.pmf(
                    away_goals, lambda_away
                )
                if home_goals > away_goals:
                    home_win += score_prob
                elif home_goals == away_goals:
                    draw += score_prob
                else:
                    away_win += score_prob

        return self._normalize([home_win, draw, away_win])

    def _poisson_margin_probabilities(self, lambda_home, lambda_away):
        max_goals = 10
        margins = {
            "home_by_2_plus": 0.0,
            "home_by_1": 0.0,
            "draw": 0.0,
            "away_by_1": 0.0,
            "away_by_2_plus": 0.0,
        }

        for home_goals in range(max_goals + 1):
            for away_goals in range(max_goals + 1):
                score_prob = poisson.pmf(home_goals, lambda_home) * poisson.pmf(
                    away_goals, lambda_away
                )
                margin = home_goals - away_goals
                if margin >= 2:
                    margins["home_by_2_plus"] += score_prob
                elif margin == 1:
                    margins["home_by_1"] += score_prob
                elif margin == 0:
                    margins["draw"] += score_prob
                elif margin == -1:
                    margins["away_by_1"] += score_prob
                else:
                    margins["away_by_2_plus"] += score_prob

        total = sum(margins.values())
        if total <= 0:
            return margins
        return {key: value / total for key, value in margins.items()}

    def _normalize(self, probabilities):
        clipped = np.clip(np.asarray(probabilities, dtype=float), 0.0, None)
        total = clipped.sum()
        if total <= 0:
            return np.array([0.34, 0.28, 0.38], dtype=float)
        return clipped / total

    def _elo_probabilities(self, team1, team2):
        rating1 = self.elo_ratings.get(team1, self.base_rating) + self.home_advantage
        rating2 = self.elo_ratings.get(team2, self.base_rating)
        rating_gap = rating1 - rating2

        home_win = 1 / (1 + np.exp(-rating_gap / 180))
        draw = 0.18 + 0.12 * np.exp(-abs(rating_gap) / 180)
        away_win = 1 - home_win

        return self._normalize([home_win * (1 - draw), draw, away_win * (1 - draw)])

    def _feature_probabilities(self, features):
        heuristic_probs = self._heuristic_feature_probabilities(features)
        if self.lgb_model is None:
            return heuristic_probs

        feature_rows = self._prepare_feature_rows(features)
        if feature_rows is None:
            return heuristic_probs

        probabilities = self.lgb_model.predict_proba(feature_rows)[0]
        return self._normalize(probabilities)

    def _heuristic_feature_probabilities(self, features):
        if not isinstance(features, dict):
            return np.array([0.34, 0.27, 0.39], dtype=float)

        market_bias = features.get("market_home_prob", 0.5) - 0.5
        rank_edge = features.get("rank_edge", 0.0)
        form_edge = features.get("form_edge", 0.0)
        scoring_edge = features.get("scoring_edge", 0.0)
        rest_edge = features.get("rest_edge", 0.0)

        home_win = 0.45 + (0.30 * market_bias) + (0.15 * rank_edge) + (0.12 * form_edge)
        home_win += (0.10 * scoring_edge) + (0.05 * rest_edge)
        draw = 0.24 - (0.05 * abs(rank_edge)) - (0.04 * abs(scoring_edge))
        away_win = 1 - home_win
        return self._normalize([home_win * (1 - draw), draw, away_win * (1 - draw)])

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

    def _expected_goals(self, team1, team2):
        rating1 = self.elo_ratings.get(team1, self.base_rating) + self.home_advantage
        rating2 = self.elo_ratings.get(team2, self.base_rating)
        rating_gap = rating1 - rating2

        lambda_home = np.clip(1.45 + rating_gap / 600, 0.4, 3.4)
        lambda_away = np.clip(1.15 - rating_gap / 750, 0.25, 3.0)
        return float(lambda_home), float(lambda_away)

    def predict_match(self, team1, team2, features):
        lambda_home, lambda_away = self._expected_goals(team1, team2)

        poisson_probs = self.poisson_probability(lambda_home, lambda_away)
        elo_probs = self._elo_probabilities(team1, team2)
        model_probs = self._feature_probabilities(features)

        weights = np.array([0.45, 0.35, 0.20], dtype=float)
        final_probs = np.average(
            np.vstack([poisson_probs, elo_probs, model_probs]),
            axis=0,
            weights=weights,
        )
        return self._normalize(final_probs)

    def handicap_probabilities(self, team1, team2, features):
        del features
        lambda_home, lambda_away = self._expected_goals(team1, team2)
        return self._poisson_margin_probabilities(lambda_home, lambda_away)

    def train_lgb(self, X, y):
        self.lgb_model = lgb.LGBMClassifier()
        self.lgb_model.fit(X, y)
