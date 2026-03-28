# Main betting assistant application

import logging
import os
import sys
import time
from datetime import date
from pathlib import Path

from tenacity import retry, stop_after_attempt, wait_exponential

try:
    from alerts.telegram import TelegramAlert
    from database.db import Database
    from features.match_features import MatchFeatureBuilder
    from models.basketball import BasketballPredictor
    from models.ensemble import EnsemblePredictor
    from models.football import FootballPredictor
    from models.handball import HandballPredictor
    from models.tennis import TennisPredictor
    from scrapers.sportybet import OddsAPI
    from staking.kelly import KellyStaking
except ModuleNotFoundError:
    from src.alerts.telegram import TelegramAlert
    from src.database.db import Database
    from src.features.match_features import MatchFeatureBuilder
    from src.models.basketball import BasketballPredictor
    from src.models.ensemble import EnsemblePredictor
    from src.models.football import FootballPredictor
    from src.models.handball import HandballPredictor
    from src.models.tennis import TennisPredictor
    from src.scrapers.sportybet import OddsAPI
    from src.staking.kelly import KellyStaking


logging.basicConfig(
    filename="betting_assistant.log",
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)


def load_dotenv():
    env_path = Path(__file__).resolve().parents[1] / ".env"
    if not env_path.exists():
        return

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        if not key or key in os.environ:
            continue

        os.environ[key] = value.strip().strip("'\"")


load_dotenv()


class BettingAssistant:
    DEFAULT_SPORTS = ["EPL", "NBA"]
    MIN_EDGE = 0.08
    MAX_EDGE = 0.35
    DEFAULT_ALLOWED_MARKETS = {
        "EPL": ("winner", "asian_spread"),
        "NBA": ("winner", "spread"),
        "ATP": ("winner",),
        "HANDBALL": ("winner",),
    }
    SAFE_MODE_MARKETS = {
        "EPL": ("winner",),
        "NBA": ("winner",),
        "ATP": ("winner",),
        "HANDBALL": ("winner",),
    }
    SAFE_MIN_ODDS = 1.7
    SAFE_MAX_ODDS = 4.5
    SAFE_MIN_PROBABILITY = 0.50
    SAFE_MAX_STAKE = 50.0
    DEFAULT_MIN_EDGE_BY_SPORT = {
        "football": 0.08,
        "basketball": 0.12,
        "tennis": 0.10,
        "handball": 0.12,
    }
    CALIBRATION_SHRINK = {
        "football": 0.80,
        "basketball": 0.72,
        "tennis": 0.76,
        "handball": 0.78,
    }
    CALIBRATION_WEIGHTS = {
        "football": 0.38,
        "basketball": 0.48,
        "tennis": 0.42,
        "handball": 0.36,
    }
    MAX_MARKET_DELTA = {
        "football": 0.18,
        "basketball": 0.14,
        "tennis": 0.16,
        "handball": 0.16,
    }
    SUPPORTED_FOOTBALL_ASIAN_LINES = {-1.0, -0.5, 0.0, 0.5, 1.0}
    COMMAND_ALIASES = {
        "?": "help",
        "help": "help",
        "sports": "leagues",
        "leagues": "leagues",
        "status": "status",
        "backtest": "backtest",
        "schedule": "schedule",
        "scheduler": "schedule",
        "preview": "check",
        "check": "check",
        "execute": "run",
        "run": "run",
        "history": "recent",
        "recent": "recent",
        "recentt": "recent",
        "telegram": "telegram-test",
        "telegram-test": "telegram-test",
        "quit": "exit",
        "exit": "exit",
    }

    def __init__(self):
        self.predictor = EnsemblePredictor(
            FootballPredictor(),
            TennisPredictor(),
            BasketballPredictor(),
            HandballPredictor(),
        )
        self.odds_api = OddsAPI()
        self.db = Database()
        self.telegram = TelegramAlert(
            os.getenv("TELEGRAM_TOKEN"),
            os.getenv("TELEGRAM_CHAT_ID"),
        )
        self.bankroll = 1000.0
        self.min_edge = self._load_float_env("MIN_EDGE", self.MIN_EDGE)
        self.max_edge = self._load_float_env("MAX_EDGE", self.MAX_EDGE)
        self.schedule_interval_minutes = int(
            self._load_float_env("SCHEDULE_INTERVAL_MINUTES", 20)
        )
        self.min_edge_by_sport = self._load_min_edge_by_sport()
        self.max_odds_by_sport = self._load_max_odds_by_sport()
        self.daily_bets = 0
        self.max_daily_bets = 15
        self.max_daily_stake = 100.0
        self.today = date.today()
        self.sports = self._load_sports()
        self.allowed_market_types = self._load_allowed_market_types()
        self.safe_mode = self._load_safe_mode()

    def _load_sports(self):
        configured = os.getenv("SPORTS_TO_CHECK")
        if configured:
            sports = [sport.strip() for sport in configured.split(",") if sport.strip()]
            if sports:
                if os.getenv("TENNIS_API_KEY") and "ATP" not in {sport.upper() for sport in sports}:
                    sports.append("ATP")
                return sports
        sports = list(self.DEFAULT_SPORTS)
        if os.getenv("TENNIS_API_KEY") and "ATP" not in {sport.upper() for sport in sports}:
            sports.append("ATP")
        return sports

    def _load_float_env(self, key, default):
        raw = os.getenv(key)
        if raw is None or str(raw).strip() == "":
            return default
        try:
            return float(raw)
        except ValueError:
            logging.warning("Invalid %s value %r; using default %s", key, raw, default)
            return default

    def _load_allowed_market_types(self):
        configured = {}
        for sport in set(self.DEFAULT_ALLOWED_MARKETS) | set(self.DEFAULT_SPORTS):
            env_key = f"MARKET_TYPES_{sport}"
            raw = os.getenv(env_key)
            if raw:
                configured[sport] = tuple(
                    value.strip().lower() for value in raw.split(",") if value.strip()
                )

        for sport, defaults in self.DEFAULT_ALLOWED_MARKETS.items():
            configured.setdefault(sport, defaults)
        return configured

    def _load_max_odds_by_sport(self):
        defaults = {
            "football": 4.5,
            "basketball": 3.5,
            "tennis": 3.5,
            "handball": 4.2,
        }
        configured = {}
        for sport, default in defaults.items():
            configured[sport] = self._load_float_env(f"MAX_ODDS_{sport.upper()}", default)
        return configured

    def _load_min_edge_by_sport(self):
        configured = {}
        for sport, default in self.DEFAULT_MIN_EDGE_BY_SPORT.items():
            configured[sport] = self._load_float_env(f"MIN_EDGE_{sport.upper()}", default)
        return configured

    def _load_safe_mode(self):
        raw = str(os.getenv("SAFE_MODE", "true")).strip().lower()
        return raw not in {"0", "false", "no", "off"}

    def _configured_market_types(self, sport, *, safe_mode=False):
        sport_key = str(sport or "").strip().upper()
        if safe_mode:
            return self.SAFE_MODE_MARKETS.get(sport_key, ("winner",))
        return self.allowed_market_types.get(sport_key, ("winner",))

    def _reset_daily_counters_if_needed(self):
        if date.today() != self.today:
            self.daily_bets = 0
            self.today = date.today()

    def _match_surface(self, sport, match):
        if str(sport or "").strip().lower() not in {"tennis", "atp"}:
            return "hard"
        surface = match.get("surface") or match.get("court_surface") or "hard"
        return str(surface).strip().lower()

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=4, max=10))
    def get_odds_with_retry(self, sport):
        return self.odds_api.get_odds(sport)

    def _predict_probabilities(self, sport, match):
        raw_features = match.get("features")
        if isinstance(raw_features, dict):
            features = raw_features
        elif raw_features:
            features = raw_features
        else:
            features = MatchFeatureBuilder.build(sport, match)
        surface = self._match_surface(sport, match)
        return self.predictor.predict(
            sport,
            match["home_team"],
            match["away_team"],
            features=features,
            surface=surface,
        )

    def _normalize_sport_for_model(self, sport):
        normalized = str(sport or "").strip().lower()
        aliases = {
            "football": "football",
            "soccer": "football",
            "soccer_epl": "football",
            "epl": "football",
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
        return aliases.get(normalized)

    def _max_odds_for_sport(self, sport):
        normalized_sport = self._normalize_sport_for_model(sport)
        return self.max_odds_by_sport.get(normalized_sport, self.SAFE_MAX_ODDS)

    def _min_edge_for_sport(self, sport):
        normalized_sport = self._normalize_sport_for_model(sport)
        return self.min_edge_by_sport.get(normalized_sport, self.min_edge)

    def _longshot_threshold_for_sport(self, sport):
        normalized_sport = self._normalize_sport_for_model(sport)
        defaults = {
            "football": 4.0,
            "basketball": 3.2,
            "tennis": 3.2,
            "handball": 3.5,
        }
        return defaults.get(normalized_sport, 4.0)

    def _calibrate_probability(self, sport, raw_probability, implied_probability):
        normalized_sport = self._normalize_sport_for_model(sport)
        neutral_probability = 1 / 3 if normalized_sport == "football" else 0.5
        shrink_weight = self.CALIBRATION_SHRINK.get(normalized_sport, 0.80)
        shrunk_probability = (shrink_weight * raw_probability) + (
            (1 - shrink_weight) * neutral_probability
        )
        market_weight = self.CALIBRATION_WEIGHTS.get(normalized_sport, 0.30)
        calibrated = ((1 - market_weight) * shrunk_probability) + (market_weight * implied_probability)
        max_delta = self.MAX_MARKET_DELTA.get(normalized_sport, 0.18)
        calibrated = min(calibrated, implied_probability + max_delta)
        return max(0.01, min(0.99, calibrated))

    def _candidate_markets(self, sport, match):
        allowed = set(self._configured_market_types(sport))
        markets = match.get("markets")
        if isinstance(markets, list) and markets:
            candidates = [market for market in markets if market.get("market_type") in allowed]
            normalized_sport = self._normalize_sport_for_model(sport)
            if normalized_sport == "football":
                filtered = []
                for market in candidates:
                    if market.get("market_type") != "asian_spread":
                        filtered.append(market)
                        continue
                    line = market.get("line")
                    if line in self.SUPPORTED_FOOTBALL_ASIAN_LINES:
                        filtered.append(market)
                return filtered
            return candidates

        odds = match.get("odds", {})
        home_odd = odds.get("home") if isinstance(odds, dict) else None
        away_odd = odds.get("away") if isinstance(odds, dict) else None
        candidates = []
        if "winner" in allowed and home_odd and home_odd > 1:
            candidates.append(
                {
                    "market_type": "winner",
                    "side": "home",
                    "odds": float(home_odd),
                    "label": "home winner",
                }
            )
        if "winner" in allowed and away_odd and away_odd > 1:
            candidates.append(
                {
                    "market_type": "winner",
                    "side": "away",
                    "odds": float(away_odd),
                    "label": "away winner",
                }
            )
        return candidates

    def _football_margin_probabilities(self, match):
        football_predictor = getattr(self.predictor, "football", None)
        if football_predictor is None or not hasattr(football_predictor, "handicap_probabilities"):
            return None

        raw_features = match.get("features")
        if isinstance(raw_features, dict):
            features = raw_features
        elif raw_features:
            features = raw_features
        else:
            features = MatchFeatureBuilder.build("football", match)

        return football_predictor.handicap_probabilities(
            match["home_team"],
            match["away_team"],
            features,
        )

    def _basketball_spread_probability(self, match, side, line):
        basketball_predictor = getattr(self.predictor, "basketball", None)
        if basketball_predictor is None or not hasattr(
            basketball_predictor, "spread_cover_probability"
        ):
            return None

        raw_features = match.get("features")
        if isinstance(raw_features, dict):
            features = raw_features
        elif raw_features:
            features = raw_features
        else:
            features = MatchFeatureBuilder.build("basketball", match)

        cover_probability = basketball_predictor.spread_cover_probability(
            match["home_team"],
            match["away_team"],
            line,
            side,
            features,
        )
        return {
            "win_prob": cover_probability,
            "push_prob": 0.0,
            "cover_prob": cover_probability,
        }

    def _market_outcomes(self, sport, match, probabilities, market):
        normalized_sport = self._normalize_sport_for_model(sport)
        side = market.get("side")
        market_type = market.get("market_type")
        line = market.get("line")

        if market_type == "winner":
            if normalized_sport == "football":
                mapping = {"home": 0, "draw": 1, "away": 2}
                index = mapping.get(side)
                if index is None:
                    return None
                win_prob = float(probabilities[index])
                return {
                    "win_prob": win_prob,
                    "push_prob": 0.0,
                    "cover_prob": win_prob,
                }
            if side == "home":
                win_prob = float(probabilities[0])
                return {"win_prob": win_prob, "push_prob": 0.0, "cover_prob": win_prob}
            if side == "away":
                win_prob = float(probabilities[1])
                return {"win_prob": win_prob, "push_prob": 0.0, "cover_prob": win_prob}
            return None

        if market_type == "asian_spread" and normalized_sport == "football":
            home_prob = float(probabilities[0])
            draw_prob = float(probabilities[1])
            away_prob = float(probabilities[2])
            if line == -0.5 and side == "home":
                return {"win_prob": home_prob, "push_prob": 0.0, "cover_prob": home_prob}
            if line == 0.5 and side == "home":
                cover_prob = home_prob + draw_prob
                return {"win_prob": cover_prob, "push_prob": 0.0, "cover_prob": cover_prob}
            if line == -0.5 and side == "away":
                return {"win_prob": away_prob, "push_prob": 0.0, "cover_prob": away_prob}
            if line == 0.5 and side == "away":
                cover_prob = away_prob + draw_prob
                return {"win_prob": cover_prob, "push_prob": 0.0, "cover_prob": cover_prob}
            if line == 0.0 and side == "home":
                return {
                    "win_prob": home_prob,
                    "push_prob": draw_prob,
                    "cover_prob": home_prob + draw_prob,
                }
            if line == 0.0 and side == "away":
                return {
                    "win_prob": away_prob,
                    "push_prob": draw_prob,
                    "cover_prob": away_prob + draw_prob,
                }

            margin_probs = self._football_margin_probabilities(match)
            if not margin_probs:
                return None

            if line == -1.0 and side == "home":
                return {
                    "win_prob": margin_probs["home_by_2_plus"],
                    "push_prob": margin_probs["home_by_1"],
                    "cover_prob": margin_probs["home_by_2_plus"] + margin_probs["home_by_1"],
                }
            if line == 1.0 and side == "home":
                return {
                    "win_prob": home_prob + draw_prob,
                    "push_prob": margin_probs["away_by_1"],
                    "cover_prob": home_prob + draw_prob + margin_probs["away_by_1"],
                }
            if line == -1.0 and side == "away":
                return {
                    "win_prob": margin_probs["away_by_2_plus"],
                    "push_prob": margin_probs["away_by_1"],
                    "cover_prob": margin_probs["away_by_2_plus"] + margin_probs["away_by_1"],
                }
            if line == 1.0 and side == "away":
                return {
                    "win_prob": away_prob + draw_prob,
                    "push_prob": margin_probs["home_by_1"],
                    "cover_prob": away_prob + draw_prob + margin_probs["home_by_1"],
                }
        if market_type == "spread" and normalized_sport == "basketball":
            return self._basketball_spread_probability(match, side, line)
        return None

    def _warning_flags(self, sport, market, recommendation):
        flags = []
        if recommendation["odds"] >= self._longshot_threshold_for_sport(sport):
            flags.append("longshot")
        if recommendation["ev"] >= 0.40:
            flags.append("high_ev")
        if recommendation["prob"] < 0.40:
            flags.append("low_confidence")
        if market.get("market_type") == "spread":
            flags.append("spread")
        return flags

    def _safe_mode_reasons(self, recommendation):
        reasons = []
        if recommendation["market_type"] not in self._configured_market_types(
            recommendation["sport"], safe_mode=True
        ):
            reasons.append("market not allowed in safe mode")
        if recommendation["odds"] < self.SAFE_MIN_ODDS:
            reasons.append("odds below safe range")
        if recommendation["odds"] > min(self.SAFE_MAX_ODDS, self._max_odds_for_sport(recommendation["sport"])):
            reasons.append("odds above safe range")
        if recommendation["prob"] < self.SAFE_MIN_PROBABILITY:
            reasons.append("model confidence too low")
        if recommendation["ev"] > self.max_edge:
            reasons.append("edge too extreme for safe mode")
        if recommendation["stake"] > self.SAFE_MAX_STAKE:
            reasons.append("stake above safe mode cap")
        return reasons

    def evaluate_match_details(self, sport, match, *, safe_mode=False):
        candidates = self._candidate_markets(sport, match)
        if not candidates:
            return {"recommendation": None, "rejections": ["no supported markets found"]}

        try:
            probabilities = self._predict_probabilities(sport, match)
        except Exception as error:
            logging.error("Prediction error for %s: %s", sport, error)
            return {"recommendation": None, "rejections": [f"prediction error: {error}"]}

        best_recommendation = None
        rejection_reasons = []
        for market in candidates:
            odds = float(market.get("odds") or 0)
            if odds <= 1:
                rejection_reasons.append(f"{market.get('label', 'market')}: invalid odds")
                continue
            if odds > self._max_odds_for_sport(sport):
                rejection_reasons.append(f"{market.get('label', 'market')}: odds above sport max")
                continue

            outcome_probs = self._market_outcomes(sport, match, probabilities, market)
            if outcome_probs is None:
                rejection_reasons.append(f"{market.get('label', 'market')}: unsupported probability mapping")
                continue

            implied_probability = 1 / odds
            calibrated_win_probability = self._calibrate_probability(
                sport,
                outcome_probs["win_prob"],
                implied_probability,
            )
            max_win_probability = max(0.0, 1.0 - outcome_probs["push_prob"])
            calibrated_win_probability = min(calibrated_win_probability, max_win_probability)
            cover_probability = calibrated_win_probability + outcome_probs["push_prob"]
            edge = (calibrated_win_probability * odds) + outcome_probs["push_prob"] - 1
            if edge <= 0 or calibrated_win_probability <= 0:
                rejection_reasons.append(f"{market.get('label', 'market')}: no value over market")
                continue
            if edge < self._min_edge_for_sport(sport):
                rejection_reasons.append(f"{market.get('label', 'market')}: edge below threshold")
                continue

            stake = KellyStaking.half_kelly_stake_with_push(
                self.bankroll,
                odds,
                calibrated_win_probability,
                outcome_probs["push_prob"],
            )
            stake = min(stake, self.max_daily_stake)
            if stake <= 0:
                rejection_reasons.append(f"{market.get('label', 'market')}: non-positive stake")
                continue

            recommendation = {
                "sport": sport,
                "match": f"{match['home_team']} vs {match['away_team']}",
                "home_team": match["home_team"],
                "away_team": match["away_team"],
                "commence_time": match.get("commence_time"),
                "bet_type": market.get("side"),
                "market_type": market.get("market_type"),
                "market_label": market.get("label"),
                "line": market.get("line"),
                "prob": cover_probability,
                "win_prob": calibrated_win_probability,
                "push_prob": outcome_probs["push_prob"],
                "raw_prob": outcome_probs["cover_prob"],
                "odds": odds,
                "ev": edge,
                "stake": stake,
            }
            recommendation["source"] = (
                "API Tennis"
                if self._normalize_sport_for_model(sport) == "tennis"
                else "SportsGameOdds"
            )
            recommendation["warning_flags"] = self._warning_flags(sport, market, recommendation)

            if safe_mode:
                safe_reasons = self._safe_mode_reasons(recommendation)
                if safe_reasons:
                    rejection_reasons.append(
                        f"{market.get('label', 'market')}: " + ", ".join(safe_reasons)
                    )
                    continue

            if not best_recommendation or recommendation["ev"] > best_recommendation["ev"]:
                best_recommendation = recommendation

        return {"recommendation": best_recommendation, "rejections": rejection_reasons}

    def evaluate_match(self, sport, match, *, safe_mode=False):
        return self.evaluate_match_details(sport, match, safe_mode=safe_mode)["recommendation"]

    def _record_recommendation(self, recommendation):
        self.db.insert_match(
            recommendation["sport"],
            recommendation["home_team"],
            recommendation["away_team"],
            recommendation["commence_time"],
            recommendation["prob"],
            recommendation["odds"],
            recommendation["ev"],
            recommendation["stake"],
            market_type=recommendation.get("market_type"),
            market_label=recommendation.get("market_label"),
            line=recommendation.get("line"),
            push_prob=recommendation.get("push_prob"),
            warning_flags=",".join(recommendation.get("warning_flags", [])),
            source=recommendation.get("source"),
        )
        self.daily_bets += 1
        self.bankroll -= recommendation["stake"]

    def _send_recommendation_alert(self, recommendation):
        if not self.telegram.configured():
            logging.info("Skipping Telegram alert because credentials are not configured")
            return

        self.telegram.send_bet_alert(
            recommendation["sport"],
            f"{recommendation['match']} ({recommendation['market_label']})",
            recommendation["prob"],
            recommendation["odds"],
            recommendation["ev"],
            recommendation["stake"],
        )

    def process_match(self, sport, match):
        self._reset_daily_counters_if_needed()
        if self.daily_bets >= self.max_daily_bets:
            logging.info("Daily bet limit reached")
            return None

        details = self.evaluate_match_details(sport, match, safe_mode=self.safe_mode)
        recommendation = details["recommendation"]
        if not recommendation:
            return None

        self._send_recommendation_alert(recommendation)
        self._record_recommendation(recommendation)
        logging.info(
            "Bet placed: %s %s stake=%.2f ev=%.4f",
            sport,
            f"{recommendation['match']} {recommendation['market_label']}",
            recommendation["stake"],
            recommendation["ev"],
        )
        return recommendation

    def run_cycle(self):
        try:
            recommendations = []
            for sport in self.sports:
                odds_data = self.get_odds_with_retry(sport)
                if not odds_data:
                    continue
                for match in odds_data[:10]:
                    recommendation = self.process_match(sport, match)
                    if recommendation:
                        recommendations.append(recommendation)
            return recommendations
        except Exception as error:
            logging.error("Error in run_cycle: %s", error)
            return None

    def run(self):
        print("\nWelcome to the AI Betting Assistant (On-Demand Odds Mode)")
        self._print_command_help()
        last_429_time = None

        while True:
            raw_cmd = input(
                "\nCommand (help/leagues/status/backtest/check/run/schedule/recent/telegram-test/exit): "
            ).strip().lower()
            cmd = self.COMMAND_ALIASES.get(raw_cmd)
            if not cmd:
                print(
                    "Unknown command. Type 'help' to see what each command does."
                )
                continue

            if cmd == "help":
                self._print_command_help()
                continue

            if cmd == "leagues":
                print("\nFetching available sports...")
                leagues = self.odds_api.get_sports()
                if leagues:
                    print("Available Sports:")
                    for sport in leagues:
                        print(f"- {sport.get('key', '?')}: {sport.get('title', '?')}")
                    print("\nConfigured tracked leagues:")
                    print(f"- {', '.join(self.sports)}")
                    print("\nRuntime config:")
                    print(f"- MIN_EDGE={self.min_edge:.2f}")
                    print(f"- MAX_EDGE={self.max_edge:.2f}")
                    print(f"- SAFE_MODE={'true' if self.safe_mode else 'false'}")
                    print("\nCurated league IDs:")
                    print("Checking a shortlist of real competition IDs against your API key...")
                    for league in self.odds_api.get_curated_leagues():
                        if league["status"] == "available":
                            detail = f"available now ({league['event_count']} events)"
                        elif league["status"] == "empty":
                            detail = "accepted but currently returned 0 events"
                        elif league["status"] == "tier_locked":
                            detail = "recognized but not included in your current API tier"
                        else:
                            detail = "not available with this exact league ID on your current plan"
                        print(
                            f"- {league['id']}: {league['name']} [{league['sport']}] -> {detail}"
                        )
                else:
                    print(
                        "Could not fetch sports. Verify your SPORTS_ODDS_API_KEY value."
                    )
            elif cmd == "status":
                self.print_status()
            elif cmd == "backtest":
                self.print_backtest_summary()
            elif cmd == "schedule":
                self.run_scheduler()
            elif cmd in {"check", "run"}:
                if last_429_time:
                    since = int(time.time() - last_429_time)
                    if since < 60:
                        print(
                            f"\nYou recently hit the rate limit. Wait {60 - since} seconds before trying again."
                        )
                        continue

                preview_only = cmd == "check"
                print(f"\nTracked leagues for this run: {', '.join(self.sports)}")
                if "ATP" in {sport.upper() for sport in self.sports}:
                    print("ATP source: API Tennis")
                print("\nFetching and processing odds...")
                summary = self.run_cycle_with_summary(preview_only=preview_only)
                if summary == "429":
                    last_429_time = time.time()
                    print(
                        "\nThe SportsGameOdds API rate-limited this request (429). Wait a bit, then retry."
                    )
                elif summary == "auth_error":
                    print(
                        "\nSportsGameOdds rejected your request with 401 Unauthorized. Verify your SPORTS_ODDS_API_KEY value."
                    )
                elif summary:
                    recommendations = summary["recommendations"]
                    sports_with_no_odds = summary["sports_with_no_odds"]
                    processed_events = summary["processed_events"]
                    rejection_samples = summary["rejection_samples"]
                    rejection_counts = summary["rejection_counts"]
                    sport_stats = summary["sport_stats"]

                    if sports_with_no_odds:
                        print(
                            "No odds were returned for: "
                            + ", ".join(sports_with_no_odds)
                        )

                    if recommendations:
                        grouped = {}
                        for row in recommendations:
                            grouped.setdefault(row["sport"], []).append(row)

                        print("\nSummary by Sport:")
                        for sport in self.sports:
                            sport_rows = grouped.get(sport, [])
                            print(f"\n[{sport}]")
                            if sport in sports_with_no_odds:
                                print("No odds returned for this sport.")
                                continue
                            if not sport_rows:
                                stats = sport_stats.get(sport, {})
                                if stats.get("processed_events", 0) > 0:
                                    print(
                                        f"No qualifying picks from {stats['processed_events']} fetched events."
                                    )
                                else:
                                    print("No events processed for this sport.")
                                continue

                            print("Match                                      Market        Prob    Odds    EV      Stake")
                            print("---------------------------------------------------------------------------------------")
                            for row in sport_rows:
                                warning_suffix = ""
                                if row.get("warning_flags"):
                                    warning_suffix = " !" + ",".join(row["warning_flags"])
                                print(
                                    f"{row['match']:<42}{row['market_label']:<14}{row['prob']:<8.2f}"
                                    f"{row['odds']:<8.2f}{row['ev']:<8.2%}${row['stake']:<7.2f}"
                                    f"{warning_suffix}"
                                )
                        print(f"Total value bets: {len(recommendations)}")
                        if preview_only:
                            print("Preview only: no alerts were sent and no bets were stored.")
                    elif processed_events > 0:
                        print(
                            f"No value bets found across {processed_events} fetched events."
                        )
                        print("Use 'run' only when you want alerts and database writes.")
                    else:
                        print("No odds were returned for the configured leagues.")

                    if rejection_samples:
                        print("\nRejected matches (sample):")
                        for item in rejection_samples[:5]:
                            print(f"- {item['match']}: {item['reason']}")
                    if rejection_counts:
                        top_reasons = sorted(
                            rejection_counts.items(),
                            key=lambda item: item[1],
                            reverse=True,
                        )[:5]
                        print("\nTop rejection reasons:")
                        for reason, count in top_reasons:
                            print(f"- {count}x {reason}")
                else:
                    print("Could not complete the odds check.")
            elif cmd == "recent":
                print("\nRecent bets:")
                df = self.db.get_recent_matches(10)
                if df.empty:
                    print("No stored bets yet.")
                    print("Use 'check' to preview picks without saving anything.")
                    print("Use 'run' to save qualifying bets and optionally send alerts.")
                else:
                    print(
                        df[
                            [
                                "sport",
                                "team1",
                                "team2",
                                "date",
                                "prediction",
                                "odds",
                                "ev",
                                "stake",
                            ]
                        ]
                    )
            elif cmd == "telegram-test":
                print("\nSending Telegram test...")
                if self.send_telegram_test():
                    print("Telegram test sent.")
                else:
                    print(
                        "Telegram test failed. Check the error above and your TELEGRAM_TOKEN / TELEGRAM_CHAT_ID values."
                    )
            elif cmd == "exit":
                print("Exiting. Goodbye!")
                break

    def _print_command_help(self):
        print("Commands:")
        print("  help          Show this guide")
        print("  leagues       List sports and curated league IDs across SportsGameOdds and API Tennis")
        print("  status        Show active leagues, sources, filters, Telegram, and scheduler config")
        print("  backtest      Summarize stored picks by sport so you can review noise and longshots")
        print("  check         Preview best picks after calibration; no alerts and no database writes")
        print("  run           Execute only safe-mode-qualified picks; sends alerts and stores them in SQLite")
        print("  schedule      Send grouped Telegram summaries every configured interval")
        print("  recent        Show bets previously stored by 'run'")
        print("  telegram-test Send a Telegram test message using your configured bot")
        print("  exit          Quit the app")
        print("\nMarkets by default: EPL winner/asian_spread, NBA winner/spread, ATP winner")
        print("Data sources: SportsGameOdds for EPL/NBA and API Tennis for ATP")
        print(f"Scheduler interval: {self.schedule_interval_minutes} minutes")
        print(f"Tracked leagues right now: {', '.join(self.sports)}")
        print("Preview warnings: !longshot, !high_ev, !low_confidence help flag noisy picks quickly.")
        print("Recommended flow: leagues -> status -> check -> telegram-test -> run -> backtest")

    def print_status(self):
        print("\nStatus:")
        print(f"- Tracked leagues: {', '.join(self.sports)}")
        print("- Data sources: SportsGameOdds for football/basketball/handball, API Tennis for ATP")
        print(f"- Telegram configured: {'yes' if self.telegram.configured() else 'no'}")
        print(f"- Scheduler interval: {self.schedule_interval_minutes} minutes")
        print(f"- Safe mode: {'on' if self.safe_mode else 'off'}")
        print(f"- MIN_EDGE: {self.min_edge:.2f}")
        print(f"- MAX_EDGE: {self.max_edge:.2f}")
        print("- Min edge by sport:")
        for sport in ("football", "basketball", "tennis", "handball"):
            print(f"  {sport}: {self.min_edge_by_sport[sport]:.2f}")
        print("- Max odds by sport:")
        for sport in ("football", "basketball", "tennis", "handball"):
            print(f"  {sport}: {self.max_odds_by_sport[sport]:.2f}")
        print("- Database path: data/betting.db")

    def print_backtest_summary(self):
        print("\nBacktest summary:")
        df = self.db.get_backtest_summary()
        if df.empty:
            print("No recorded picks yet.")
            print("Use 'run' to store picks first, then review the summary here.")
            return

        display = df.copy()
        for column in ("avg_ev", "avg_odds", "total_pnl"):
            if column in display:
                display[column] = display[column].fillna(0.0)
        print(
            display[
                [
                    "sport",
                    "picks",
                    "avg_ev",
                    "avg_odds",
                    "longshots",
                    "settled_picks",
                    "total_pnl",
                ]
            ]
        )

    def run_cycle_with_summary(self, preview_only=True):
        try:
            summary = []
            skipped_sports = []
            sports_with_no_odds = []
            processed_events = 0
            rejection_samples = []
            rejection_counts = {}
            sport_stats = {
                sport: {"processed_events": 0, "recommendations": 0}
                for sport in self.sports
            }
            for sport in self.sports:
                odds_data = self.get_odds_with_retry(sport)
                if odds_data is None:
                    print(f"Error fetching odds for {sport}.")
                    if self.odds_api.last_status_code == 429:
                        return "429"
                    if self.odds_api.last_status_code == 401:
                        return "auth_error"
                    skipped_sports.append(sport)
                    continue
                if not odds_data:
                    sports_with_no_odds.append(sport)
                    continue

                for match in odds_data[:10]:
                    processed_events += 1
                    sport_stats[sport]["processed_events"] += 1
                    details = self.evaluate_match_details(
                        sport,
                        match,
                        safe_mode=not preview_only and self.safe_mode,
                    )
                    recommendation = details["recommendation"]
                    if not recommendation:
                        for reason in details["rejections"][:3]:
                            rejection_counts[reason] = rejection_counts.get(reason, 0) + 1
                        if len(rejection_samples) < 8 and details["rejections"]:
                            rejection_samples.append(
                                {
                                    "match": f"{match['home_team']} vs {match['away_team']}",
                                    "reason": details["rejections"][0],
                                }
                            )
                        continue
                    summary.append(recommendation)
                    sport_stats[sport]["recommendations"] += 1
                    if not preview_only and self.daily_bets < self.max_daily_bets:
                        self._send_recommendation_alert(recommendation)
                        self._record_recommendation(recommendation)

            if skipped_sports:
                print(f"Skipped unsupported or unavailable sports: {', '.join(skipped_sports)}")
            return {
                "recommendations": summary,
                "sports_with_no_odds": sports_with_no_odds,
                "processed_events": processed_events,
                "rejection_samples": rejection_samples,
                "rejection_counts": rejection_counts,
                "sport_stats": sport_stats,
            }
        except Exception as error:
            logging.error("Error in run_cycle_with_summary: %s", error)
            return None

    def send_telegram_test(self):
        if not self.telegram.configured():
            print("Telegram is not configured.")
            return False

        try:
            for sport in self.sports:
                odds_data = self.get_odds_with_retry(sport)
                if not odds_data:
                    continue

                recommendation = self.evaluate_match(sport, odds_data[0])
                if recommendation:
                    self._send_recommendation_alert(recommendation)
                    return True

                first_match = odds_data[0]
                home_odds = first_match.get("odds", {}).get("home")
                if home_odds:
                    self.telegram.send_alert(
                        "<b>Telegram odds test</b>\n"
                        f"Sport: {sport}\n"
                        f"Match: {first_match['home_team']} vs {first_match['away_team']}\n"
                        f"Home odds: {float(home_odds):.2f}\n"
                        f"Start: {first_match.get('commence_time', 'unknown')}"
                    )
                    return True
            return False
        except Exception as error:
            logging.error("Error in send_telegram_test: %s", error)
            print(f"Telegram test error: {error}")
            return False

    def run_scheduler(self):
        if not self.telegram.configured():
            print("Telegram is not configured.")
            return

        interval_seconds = max(60, int(self.schedule_interval_minutes * 60))
        print(
            f"\nStarting scheduler. Grouped Telegram summaries will be sent every "
            f"{self.schedule_interval_minutes} minutes. Press Ctrl+C to stop."
        )

        try:
            while True:
                print("\nRunning scheduled odds check...")
                summary = self.run_cycle_with_summary(preview_only=True)
                if isinstance(summary, dict):
                    self.telegram.send_grouped_summary(
                        summary["recommendations"],
                        sport_stats=summary["sport_stats"],
                        title="Scheduled Odds Summary",
                    )
                    print("Telegram summary sent.")
                elif summary == "429":
                    print("Rate limited. Will retry on the next interval.")
                elif summary == "auth_error":
                    print("Authorization error. Check SPORTS_ODDS_API_KEY.")
                    return
                else:
                    print("Scheduled check failed.")
                time.sleep(interval_seconds)
        except KeyboardInterrupt:
            print("\nScheduler stopped.")


if __name__ == "__main__":
    assistant = BettingAssistant()
    if len(sys.argv) > 1 and sys.argv[1] == "--schedule":
        assistant.run_scheduler()
    elif len(sys.argv) > 1 and sys.argv[1] == "--status":
        assistant.print_status()
    else:
        assistant.run()
