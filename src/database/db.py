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

    def insert_match(self, sport, team1, team2, date, prediction, odds, ev, stake):
        with self.conn:
            self.conn.execute('''
                INSERT INTO matches (sport, team1, team2, date, prediction, odds, ev, stake)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ''', (sport, team1, team2, date, prediction, odds, ev, stake))

    def insert_odds(self, match_id, bookmaker, home_odds, draw_odds, away_odds, timestamp):
        with self.conn:
            self.conn.execute('''
                INSERT INTO odds (match_id, bookmaker, home_odds, draw_odds, away_odds, timestamp)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (match_id, bookmaker, home_odds, draw_odds, away_odds, timestamp))

    def get_recent_matches(self, limit=100):
        return pd.read_sql('SELECT * FROM matches ORDER BY date DESC LIMIT ?', self.conn, params=(limit,))

    def close(self):
        self.conn.close()
