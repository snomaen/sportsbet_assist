# Feature engineering helpers for match-level prediction.


class MatchFeatureBuilder:
    FEATURE_ORDER = [
        "market_home_prob",
        "market_away_prob",
        "market_overround",
        "rank_edge",
        "form_edge",
        "scoring_edge",
        "rest_edge",
        "name_edge",
        "surface_code",
    ]

    SURFACE_CODES = {"hard": 0.0, "clay": 1.0, "grass": 2.0}

    @classmethod
    def build(cls, sport, match):
        odds = match.get("odds", {}) if isinstance(match.get("odds"), dict) else {}
        home_odd = cls._safe_float(odds.get("home"))
        away_odd = cls._safe_float(odds.get("away"))
        sport_key = str(sport or "").strip().lower()

        market_home_prob = (1 / home_odd) if home_odd and home_odd > 1 else 0.5
        market_away_prob = (1 / away_odd) if away_odd and away_odd > 1 else max(
            0.0, 1.0 - market_home_prob
        )
        market_overround = max(0.0, (market_home_prob + market_away_prob) - 1.0)

        home_team = str(match.get("home_team", ""))
        away_team = str(match.get("away_team", ""))

        features = {
            "market_home_prob": cls._sport_market_prob(sport_key, market_home_prob),
            "market_away_prob": cls._sport_market_prob(sport_key, market_away_prob),
            "market_overround": market_overround,
            "rank_edge": cls._rank_edge(match),
            "form_edge": cls._sport_edge_scale(sport_key, cls._form_edge(match)),
            "scoring_edge": cls._sport_edge_scale(sport_key, cls._scoring_edge(match)),
            "rest_edge": cls._rest_edge(match),
            "name_edge": cls._name_edge(home_team, away_team),
            "surface_code": cls._surface_code(sport, match),
        }
        return features

    @classmethod
    def to_vector(cls, features):
        return [float(features.get(key, 0.0)) for key in cls.FEATURE_ORDER]

    @staticmethod
    def _safe_float(value, default=None):
        try:
            if value is None or value == "":
                return default
            return float(value)
        except (TypeError, ValueError):
            return default

    @classmethod
    def _normalized_difference(cls, home_value, away_value, scale=1.0):
        home = cls._safe_float(home_value)
        away = cls._safe_float(away_value)
        if home is None or away is None:
            return 0.0
        return max(-1.0, min(1.0, (home - away) / scale))

    @staticmethod
    def _sport_market_prob(sport, probability):
        if sport in {"tennis", "atp"}:
            return 0.5 + ((probability - 0.5) * 0.85)
        if sport in {"basketball", "nba"}:
            return 0.5 + ((probability - 0.5) * 0.90)
        return probability

    @staticmethod
    def _sport_edge_scale(sport, value):
        if sport in {"tennis", "atp"}:
            return value * 0.75
        if sport in {"basketball", "nba"}:
            return value * 0.85
        return value

    @classmethod
    def _rank_edge(cls, match):
        home_rank = cls._first_present(
            match,
            "home_rank",
            "home_ranking",
            "home_seed",
            "home_team_rank",
        )
        away_rank = cls._first_present(
            match,
            "away_rank",
            "away_ranking",
            "away_seed",
            "away_team_rank",
        )
        if home_rank is None or away_rank is None:
            return 0.0
        return max(-1.0, min(1.0, (away_rank - home_rank) / 50))

    @classmethod
    def _form_edge(cls, match):
        home_form = cls._coerce_form(match.get("home_form"))
        away_form = cls._coerce_form(match.get("away_form"))
        if home_form is None and away_form is None:
            home_form = cls._safe_float(match.get("home_recent_win_pct"), 0.5)
            away_form = cls._safe_float(match.get("away_recent_win_pct"), 0.5)
        return max(-1.0, min(1.0, (home_form or 0.5) - (away_form or 0.5)))

    @classmethod
    def _scoring_edge(cls, match):
        home_metric = cls._first_present(
            match,
            "home_points_per_game",
            "home_goals_for",
            "home_efficiency",
        )
        away_metric = cls._first_present(
            match,
            "away_points_per_game",
            "away_goals_for",
            "away_efficiency",
        )
        return cls._normalized_difference(home_metric, away_metric, scale=25.0)

    @classmethod
    def _rest_edge(cls, match):
        return cls._normalized_difference(
            match.get("home_rest_days"),
            match.get("away_rest_days"),
            scale=7.0,
        )

    @staticmethod
    def _name_edge(home_team, away_team):
        if not home_team and not away_team:
            return 0.0
        home_score = len(home_team.replace(" ", ""))
        away_score = len(away_team.replace(" ", ""))
        total = max(home_score + away_score, 1)
        return (home_score - away_score) / total

    @classmethod
    def _surface_code(cls, sport, match):
        if str(sport or "").strip().lower() not in {"tennis", "atp"}:
            return 0.0
        surface = str(match.get("surface") or match.get("court_surface") or "hard").lower()
        return cls.SURFACE_CODES.get(surface, 3.0)

    @staticmethod
    def _coerce_form(value):
        if value is None:
            return None
        if isinstance(value, (int, float)):
            return max(0.0, min(1.0, float(value)))
        text = str(value).strip().upper()
        if not text:
            return None
        wins = sum(1 for char in text if char == "W")
        total = sum(1 for char in text if char in {"W", "L"})
        if total == 0:
            return None
        return wins / total

    @classmethod
    def _first_present(cls, match, *keys):
        for key in keys:
            value = cls._safe_float(match.get(key))
            if value is not None:
                return value
        return None
