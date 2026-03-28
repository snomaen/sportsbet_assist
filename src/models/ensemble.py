# Ensemble router for sport-specific predictors.


class EnsemblePredictor:
    SPORT_ALIASES = {
        "football": "football",
        "soccer_epl": "football",
        "epl": "football",
        "soccer": "football",
        "bundesliga": "football",
        "la_liga": "football",
        "laliga": "football",
        "uefa_champions_league": "football",
        "ucl": "football",
        "tennis": "tennis",
        "atp": "tennis",
        "basketball": "basketball",
        "basketball_nba": "basketball",
        "nba": "basketball",
        "handball": "handball",
    }

    def __init__(self, football_predictor, tennis_predictor, basketball_predictor, handball_predictor=None):
        self.football = football_predictor
        self.tennis = tennis_predictor
        self.basketball = basketball_predictor
        self.handball = handball_predictor

    def _normalize_sport(self, sport):
        normalized = str(sport or "").strip().lower()
        return self.SPORT_ALIASES.get(normalized)

    def predict(self, sport, home_or_player1, away_or_player2, *, features=None, surface="hard"):
        normalized_sport = self._normalize_sport(sport)
        features = features or []

        if normalized_sport == "football":
            return self.football.predict_match(home_or_player1, away_or_player2, features)
        if normalized_sport == "tennis":
            return self.tennis.predict_match(home_or_player1, away_or_player2, surface, features)
        if normalized_sport == "basketball":
            return self.basketball.predict_match(home_or_player1, away_or_player2, features)
        if normalized_sport == "handball" and self.handball is not None:
            return self.handball.predict_match(home_or_player1, away_or_player2, features)

        raise ValueError(f"Unsupported sport: {sport}")
