# Database module using SQLite

import os
import sqlite3
import pandas as pd

class Database:
    def __init__(self, db_path='data/betting.db'):
        db_dir = os.path.dirname(db_path)
        if db_dir:
            os.makedirs(db_dir, exist_ok=True)
        self.conn = sqlite3.connect(db_path)
        self.create_tables()

    def create_tables(self):
        with self.conn:
            self.conn.execute('''
                CREATE TABLE IF NOT EXISTS matches (
                    id INTEGER PRIMARY KEY,
                    sport TEXT,
                    team1 TEXT,
                    team2 TEXT,
                    date TEXT,
                    prediction REAL,
                    odds REAL,
                    ev REAL,
                    stake REAL,
                    market_type TEXT,
                    market_label TEXT,
                    line REAL,
                    push_prob REAL,
                    warning_flags TEXT,
                    source TEXT,
                    closing_odds REAL,
                    pnl REAL,
                    result TEXT
                )
            ''')
            self.conn.execute('''
                CREATE TABLE IF NOT EXISTS odds (
                    id INTEGER PRIMARY KEY,
                    match_id INTEGER,
                    bookmaker TEXT,
                    home_odds REAL,
                    draw_odds REAL,
                    away_odds REAL,
                    timestamp TEXT
                )
            ''')
            self._ensure_match_columns()

    def _ensure_match_columns(self):
        existing = {
            row[1] for row in self.conn.execute("PRAGMA table_info(matches)").fetchall()
        }
        wanted = {
            "market_type": "TEXT",
            "market_label": "TEXT",
            "line": "REAL",
            "push_prob": "REAL",
            "warning_flags": "TEXT",
            "source": "TEXT",
            "closing_odds": "REAL",
            "pnl": "REAL",
        }
        for name, column_type in wanted.items():
            if name not in existing:
                self.conn.execute(f"ALTER TABLE matches ADD COLUMN {name} {column_type}")

    def insert_match(
        self,
        sport,
        team1,
        team2,
        date,
        prediction,
        odds,
        ev,
        stake,
        market_type=None,
        market_label=None,
        line=None,
        push_prob=None,
        warning_flags=None,
        source=None,
    ):
        with self.conn:
            self.conn.execute('''
                INSERT INTO matches (
                    sport, team1, team2, date, prediction, odds, ev, stake,
                    market_type, market_label, line, push_prob, warning_flags, source
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                sport, team1, team2, date, prediction, odds, ev, stake,
                market_type, market_label, line, push_prob, warning_flags, source,
            ))

    def insert_odds(self, match_id, bookmaker, home_odds, draw_odds, away_odds, timestamp):
        with self.conn:
            self.conn.execute('''
                INSERT INTO odds (match_id, bookmaker, home_odds, draw_odds, away_odds, timestamp)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (match_id, bookmaker, home_odds, draw_odds, away_odds, timestamp))

    def get_recent_matches(self, limit=100):
        return pd.read_sql('SELECT * FROM matches ORDER BY date DESC LIMIT ?', self.conn, params=(limit,))

    def get_backtest_summary(self):
        return pd.read_sql(
            '''
            SELECT
                sport,
                COUNT(*) AS picks,
                AVG(ev) AS avg_ev,
                AVG(odds) AS avg_odds,
                SUM(CASE WHEN warning_flags LIKE '%longshot%' THEN 1 ELSE 0 END) AS longshots,
                SUM(CASE WHEN pnl IS NOT NULL THEN 1 ELSE 0 END) AS settled_picks,
                COALESCE(SUM(pnl), 0) AS total_pnl
            FROM matches
            GROUP BY sport
            ORDER BY sport
            ''',
            self.conn,
        )

    def close(self):
        self.conn.close()
