# API Tennis client for ATP fixtures and match-winner odds.

import os
from datetime import date, timedelta

import requests


class TennisAPI:
    EVENT_TYPE_NAMES = {
        "ATP": "Atp Singles",
    }

    def __init__(self, api_key=None, session=None):
        self.api_key = api_key or os.getenv("TENNIS_API_KEY")
        self.base_url = "https://api.api-tennis.com/tennis/"
        self.session = session or requests.Session()
        self.last_error = None
        self._event_type_cache = {}

    def _request(self, params):
        if not self.api_key:
            self.last_error = "Missing TENNIS_API_KEY environment variable"
            return {"ok": False, "error": self.last_error}

        payload = dict(params)
        payload["APIkey"] = self.api_key

        try:
            response = self.session.get(self.base_url, params=payload, timeout=30)
            response.raise_for_status()
            data = response.json()
        except requests.RequestException as error:
            self.last_error = str(error)
            return {"ok": False, "error": self.last_error}
        except ValueError:
            self.last_error = "Invalid JSON response from API Tennis"
            return {"ok": False, "error": self.last_error}

        if str(data.get("success")) not in {"1", "true", "True"}:
            self.last_error = data.get("message") or data.get("error") or "API Tennis request failed"
            return {"ok": False, "error": self.last_error}

        self.last_error = None
        return {"ok": True, "data": data.get("result")}

    def _event_type_key_for(self, sport):
        sport_key = str(sport or "").strip().upper()
        if sport_key in self._event_type_cache:
            return self._event_type_cache[sport_key]

        target_name = self.EVENT_TYPE_NAMES.get(sport_key)
        if not target_name:
            return None

        result = self._request({"method": "get_events"})
        if not result["ok"] or not isinstance(result["data"], list):
            return None

        for event_type in result["data"]:
            name = str(event_type.get("event_type_type") or "").strip()
            if name.lower() == target_name.lower():
                event_type_key = str(event_type.get("event_type_key") or "").strip()
                if event_type_key:
                    self._event_type_cache[sport_key] = event_type_key
                    return event_type_key
        return None

    def _date_window(self):
        start = date.today()
        stop = start + timedelta(days=2)
        return start.isoformat(), stop.isoformat()

    def _best_price(self, bookmaker_prices):
        if not isinstance(bookmaker_prices, dict):
            return None

        best = None
        for value in bookmaker_prices.values():
            try:
                price = float(value)
            except (TypeError, ValueError):
                continue
            if price <= 1:
                continue
            if best is None or price > best:
                best = price
        return best

    def _normalize_odds(self, match_key, odds_payload):
        if not isinstance(odds_payload, dict):
            return {}

        match_odds = odds_payload.get(str(match_key)) or odds_payload.get(match_key)
        if not isinstance(match_odds, dict):
            return {}

        home_away = match_odds.get("Home/Away")
        if not isinstance(home_away, dict):
            return {}

        home_price = self._best_price(home_away.get("Home"))
        away_price = self._best_price(home_away.get("Away"))
        odds = {}
        markets = []

        if home_price:
            odds["home"] = home_price
            markets.append(
                {
                    "market_id": f"{match_key}-winner-home",
                    "market_type": "winner",
                    "side": "home",
                    "line": None,
                    "odds": home_price,
                    "label": "home winner",
                    "sport": "ATP",
                }
            )
        if away_price:
            odds["away"] = away_price
            markets.append(
                {
                    "market_id": f"{match_key}-winner-away",
                    "market_type": "winner",
                    "side": "away",
                    "line": None,
                    "odds": away_price,
                    "label": "away winner",
                    "sport": "ATP",
                }
            )

        return {"odds": odds, "markets": markets}

    def _normalize_fixture(self, fixture, odds_payload):
        match_key = fixture.get("event_key")
        normalized_odds = self._normalize_odds(match_key, odds_payload)
        commence_time = None
        event_date = str(fixture.get("event_date") or "").strip()
        event_time = str(fixture.get("event_time") or "").strip()
        if event_date:
            commence_time = f"{event_date}T{event_time or '00:00'}:00"

        return {
            "id": match_key,
            "sport": "ATP",
            "home_team": str(fixture.get("event_first_player") or "").strip(),
            "away_team": str(fixture.get("event_second_player") or "").strip(),
            "commence_time": commence_time,
            "surface": fixture.get("surface") or fixture.get("court_surface") or "hard",
            "odds": normalized_odds.get("odds", {}),
            "markets": normalized_odds.get("markets", []),
            "tournament_name": fixture.get("tournament_name"),
            "event_type_type": fixture.get("event_type_type"),
        }

    def get_odds(self, sport):
        sport_key = str(sport or "").strip().upper()
        event_type_key = self._event_type_key_for(sport_key)
        if not event_type_key:
            self.last_error = f"Unsupported or unavailable tennis event type for {sport_key}"
            print(f"Error fetching odds: {self.last_error}")
            return None

        date_start, date_stop = self._date_window()
        fixtures_result = self._request(
            {
                "method": "get_fixtures",
                "date_start": date_start,
                "date_stop": date_stop,
                "event_type_key": event_type_key,
            }
        )
        if not fixtures_result["ok"]:
            print(f"Error fetching odds: {fixtures_result['error']}")
            return None

        fixtures = fixtures_result["data"]
        if not isinstance(fixtures, list):
            print("Error fetching odds: unexpected API Tennis fixtures format")
            return None

        normalized_fixtures = []
        for fixture in fixtures:
            if str(fixture.get("event_live") or "").strip() == "1":
                continue
            if str(fixture.get("event_status") or "").strip().lower() == "finished":
                continue

            odds_result = self._request(
                {
                    "method": "get_odds",
                    "match_key": fixture.get("event_key"),
                }
            )
            if not odds_result["ok"]:
                continue

            normalized = self._normalize_fixture(fixture, odds_result["data"])
            if normalized["home_team"] and normalized["away_team"] and normalized["odds"]:
                normalized_fixtures.append(normalized)

        return normalized_fixtures
