# Multi-source odds client:
# - SportsGameOdds for football and basketball
# - API Tennis for ATP tennis

import os
import requests

try:
    from scrapers.tennis_api import TennisAPI
except ModuleNotFoundError:
    from src.scrapers.tennis_api import TennisAPI


class OddsAPI:
    CURATED_LEAGUES = [
        {"id": "EPL", "name": "English Premier League", "sport": "soccer"},
        {"id": "BUNDESLIGA", "name": "German Bundesliga", "sport": "soccer"},
        {"id": "LA_LIGA", "name": "Spanish La Liga", "sport": "soccer"},
        {"id": "UEFA_CHAMPIONS_LEAGUE", "name": "UEFA Champions League", "sport": "soccer"},
        {"id": "NBA", "name": "NBA", "sport": "basketball"},
        {"id": "EUROLEAGUE", "name": "EuroLeague Basketball", "sport": "basketball"},
        {"id": "HANDBALL", "name": "Handball", "sport": "handball"},
        {"id": "ATP", "name": "ATP Tennis", "sport": "tennis"},
    ]
    LEAGUE_ALIASES = {
        "soccer": "EPL",
        "football": "EPL",
        "soccer_epl": "EPL",
        "basketball": "NBA",
        "basketball_nba": "NBA",
        "tennis": "ATP",
        "atp": "ATP",
        "nba": "NBA",
        "handball": "HANDBALL",
        "epl": "EPL",
        "bundesliga": "BUNDESLIGA",
        "la_liga": "LA_LIGA",
        "laliga": "LA_LIGA",
        "uefa_champions_league": "UEFA_CHAMPIONS_LEAGUE",
        "ucl": "UEFA_CHAMPIONS_LEAGUE",
        "euroleague": "EUROLEAGUE",
    }

    def __init__(self, api_key=None):
        self.api_key = (
            api_key
            or os.getenv("SPORTS_ODDS_API_KEY")
            or os.getenv("ODDS_API_KEY")
        )
        self.base_url = "https://api.sportsgameodds.com/v2"
        self.session = requests.Session()
        self.tennis_api = TennisAPI()
        self.last_status_code = None

    def _request(self, path, params=None):
        if not self.api_key:
            self.last_status_code = None
            return {
                "ok": False,
                "status_code": None,
                "error": "Missing SPORTS_ODDS_API_KEY environment variable",
            }

        headers = {"X-API-Key": self.api_key}
        response = self.session.get(
            f"{self.base_url}{path}",
            params=params or {},
            headers=headers,
            timeout=30,
        )
        self.last_status_code = response.status_code
        if response.status_code == 200:
            return {"ok": True, "data": response.json(), "status_code": 200}

        error = f"HTTP {response.status_code}"
        try:
            payload = response.json()
            if isinstance(payload, dict):
                message = payload.get("message") or payload.get("error")
                if message:
                    error = f"HTTP {response.status_code}: {message}"
        except ValueError:
            pass

        return {"ok": False, "status_code": response.status_code, "error": error}

    def _league_id_for(self, sport):
        normalized = str(sport or "").strip().lower()
        return self.LEAGUE_ALIASES.get(normalized, str(sport or "").strip())

    def _coerce_text(self, value):
        if value is None:
            return ""
        return str(value)

    def _extract_teams(self, event):
        home_team = (
            event.get("homeTeamName")
            or event.get("homeTeam")
            or event.get("home_team")
            or ""
        )
        away_team = (
            event.get("awayTeamName")
            or event.get("awayTeam")
            or event.get("away_team")
            or ""
        )

        teams = event.get("teams")
        if isinstance(teams, list) and len(teams) >= 2:
            if not home_team:
                home_team = teams[0].get("name") or teams[0].get("teamName") or ""
            if not away_team:
                away_team = teams[1].get("name") or teams[1].get("teamName") or ""
        elif isinstance(teams, dict):
            home = teams.get("home") or {}
            away = teams.get("away") or {}
            if not home_team:
                home_team = self._team_name(home)
            if not away_team:
                away_team = self._team_name(away)

        return self._coerce_text(home_team), self._coerce_text(away_team)

    def _team_name(self, team):
        if not isinstance(team, dict):
            return ""

        names = team.get("names")
        if isinstance(names, dict):
            return (
                names.get("long")
                or names.get("medium")
                or names.get("short")
                or names.get("location")
                or ""
            )

        return team.get("name") or team.get("teamName") or ""

    def _american_to_decimal(self, odds_value):
        text = self._coerce_text(odds_value).strip()
        if not text:
            return None

        try:
            numeric = float(text)
        except ValueError:
            return None

        if numeric == 0:
            return None
        if -20 < numeric < 20:
            return numeric if numeric > 1 else None
        if numeric > 0:
            return round((numeric / 100.0) + 1.0, 4)
        return round((100.0 / abs(numeric)) + 1.0, 4)

    def _best_market_price(self, market):
        if not isinstance(market, dict):
            return None

        book_odds = self._american_to_decimal(market.get("bookOdds"))
        if book_odds:
            return book_odds

        fair_odds = self._american_to_decimal(market.get("fairOdds"))
        if fair_odds:
            return fair_odds

        by_bookmaker = market.get("byBookmaker")
        if isinstance(by_bookmaker, dict):
            for bookmaker_price in by_bookmaker.values():
                if not isinstance(bookmaker_price, dict):
                    continue
                if bookmaker_price.get("available") is False:
                    continue
                candidate = self._american_to_decimal(bookmaker_price.get("odds"))
                if candidate:
                    return candidate

        return None

    def _market_label(self, market_type, side, line=None):
        if market_type == "winner":
            return f"{side} winner"
        if market_type in {"asian_spread", "spread"}:
            sign = "+" if line and line > 0 else ""
            return f"{side} {sign}{line}"
        return f"{market_type}:{side}"

    def _normalize_market_type(self, sport, market):
        bet_type = self._coerce_text(market.get("betTypeID") or market.get("betType")).lower()
        market_name = self._coerce_text(market.get("marketName") or market.get("name")).lower()
        period = self._coerce_text(market.get("periodID")).lower()
        normalized_sport = self._league_id_for(sport).lower()

        if period and period not in {"game", "match", "regulation", "full", "full_match"}:
            return None
        if any(token in market_name for token in ("1st half", "1st quarter", "1st period", "1st 10")):
            return None
        if bet_type in {"ml", "ml3way"} or "moneyline" in market_name:
            return "winner"
        if bet_type == "sp" and "full match" in market_name:
            if normalized_sport in {"epl", "bundesliga", "la_liga", "uefa_champions_league"}:
                return "asian_spread"
            if normalized_sport in {"nba", "handball"}:
                return "spread"
        return None

    def _extract_supported_markets(self, sport, event):
        normalized_sport = self._league_id_for(sport)
        supported_markets = []
        odds_payload = event.get("odds")
        if not isinstance(odds_payload, dict):
            return supported_markets

        for market_id, market in odds_payload.items():
            if not isinstance(market, dict):
                continue

            market_type = self._normalize_market_type(sport, market)
            if not market_type:
                continue

            side = self._coerce_text(market.get("sideID") or market.get("side")).lower()
            if side not in {"home", "away", "draw"}:
                continue

            line = None
            if market_type in {"asian_spread", "spread"}:
                try:
                    line = float(market.get("bookSpread") or market.get("fairSpread"))
                except (TypeError, ValueError):
                    continue

            price = self._best_market_price(market)
            if not price or price <= 1:
                continue

            supported_markets.append(
                {
                    "market_id": market_id,
                    "market_type": market_type,
                    "side": side,
                    "line": line,
                    "odds": price,
                    "label": self._market_label(market_type, side, line),
                    "sport": normalized_sport,
                }
            )

        return supported_markets

    def _extract_moneyline_prices(self, event):
        home_price = None
        away_price = None
        odds_sources = []
        for key in ("odds", "sportsbooks", "bookmakers"):
            value = event.get(key)
            if isinstance(value, list):
                odds_sources.extend(value)
            elif isinstance(value, dict):
                odds_sources.extend(value.values())

        for source in odds_sources:
            markets = source.get("markets") if isinstance(source, dict) else None
            if isinstance(markets, list):
                candidate_markets = markets
            elif isinstance(source, dict):
                candidate_markets = [source]
            else:
                continue

            for market in candidate_markets:
                market_name = self._coerce_text(
                    market.get("name")
                    or market.get("marketName")
                    or market.get("betType")
                    or market.get("betTypeID")
                ).lower()
                if market_name and all(
                    token not in market_name for token in ("moneyline", "h2h", "ml")
                ):
                    continue

                side = self._coerce_text(
                    market.get("sideID")
                    or market.get("side")
                    or market.get("designation")
                    or market.get("name")
                ).lower()
                price = self._best_market_price(market)
                if side in ("home", "1") and price and not home_price:
                    home_price = price
                elif side in ("away", "2") and price and not away_price:
                    away_price = price

                outcomes = market.get("outcomes") or market.get("odds") or []
                if not isinstance(outcomes, list):
                    continue

                for outcome in outcomes:
                    side = self._coerce_text(
                        outcome.get("name") or outcome.get("designation") or outcome.get("side")
                    ).lower()
                    raw_price = (
                        outcome.get("price")
                        or outcome.get("odds")
                        or outcome.get("decimal")
                    )
                    price = self._american_to_decimal(raw_price)
                    if side in ("home", "1") and price and not home_price:
                        home_price = price
                    elif side in ("away", "2") and price and not away_price:
                        away_price = price

        return home_price, away_price

    def _normalize_event(self, league_id, event):
        home_team, away_team = self._extract_teams(event)
        home_price, away_price = self._extract_moneyline_prices(event)
        markets = self._extract_supported_markets(league_id, event)
        return {
            "id": event.get("eventID") or event.get("id"),
            "sport": league_id,
            "home_team": home_team,
            "away_team": away_team,
            "commence_time": (
                event.get("startsAt")
                or (event.get("status") or {}).get("startsAt")
                or event.get("commence_time")
            ),
            "odds": {
                key: value
                for key, value in {"home": home_price, "away": away_price}.items()
                if value
            },
            "markets": markets,
        }

    def get_odds(self, sport, regions="us", markets="h2h", odds_format="decimal"):
        del regions, markets, odds_format
        league_id = self._league_id_for(sport)
        if league_id == "ATP":
            return self.tennis_api.get_odds(league_id)
        result = self._request("/events", {"leagueID": league_id, "oddsAvailable": "true"})
        if not result["ok"]:
            print(f"Error fetching odds: {result['error']}")
            return None

        payload = result["data"]
        events = payload.get("data", payload) if isinstance(payload, dict) else payload
        if not isinstance(events, list):
            print("Error fetching odds: unexpected SportsGameOdds response format")
            return None

        normalized_events = [self._normalize_event(league_id, event) for event in events]
        return [event for event in normalized_events if event["home_team"] and event["away_team"]]

    def get_sports(self):
        result = self._request("/sports")
        if not result["ok"]:
            print(f"Error fetching leagues: {result['error']}")
            return None

        payload = result["data"]
        sports = payload.get("data", payload) if isinstance(payload, dict) else payload
        if not isinstance(sports, list):
            print("Error fetching leagues: unexpected SportsGameOdds response format")
            return None

        normalized_sports = []
        for sport in sports:
            normalized_sports.append(
                {
                    "key": sport.get("leagueID") or sport.get("sportID") or sport.get("id") or "?",
                    "title": sport.get("name") or sport.get("title") or sport.get("sport") or "?",
                }
            )
        return normalized_sports

    def get_curated_leagues(self):
        leagues = []
        for league in self.CURATED_LEAGUES:
            if league["id"] == "ATP":
                tennis_events = self.tennis_api.get_odds("ATP")
                if tennis_events is None:
                    status = "unavailable"
                    error = str(self.tennis_api.last_error or "").lower()
                    if "missing tennis_api_key" in error:
                        status = "unavailable"
                    leagues.append({**league, "status": status, "event_count": 0})
                else:
                    status = "available" if tennis_events else "empty"
                    leagues.append(
                        {**league, "status": status, "event_count": len(tennis_events)}
                    )
                continue

            result = self._request(
                "/events",
                {"leagueID": league["id"], "oddsAvailable": "true"},
            )
            if result["ok"]:
                payload = result["data"]
                events = payload.get("data", payload) if isinstance(payload, dict) else payload
                event_count = len(events) if isinstance(events, list) else 0
                status = "available" if event_count > 0 else "empty"
                leagues.append({**league, "status": status, "event_count": event_count})
                continue

            error = str(result.get("error") or "").lower()
            if "subscription tier" in error or "upgrade to unlock" in error:
                status = "tier_locked"
            else:
                status = "unavailable"
            leagues.append({**league, "status": status, "event_count": 0})
        return leagues
