# Telegram alerts

import os

import telebot


class TelegramAlert:
    def __init__(self, token, chat_id):
        self.bot = telebot.TeleBot(token, parse_mode="HTML") if token else None
        self.chat_id = chat_id

    def configured(self):
        return bool(self.bot and self.chat_id)

    def send_alert(self, message):
        if not self.configured():
            raise ValueError("Missing TELEGRAM_TOKEN or TELEGRAM_CHAT_ID")
        self.bot.send_message(self.chat_id, message)

    def send_grouped_summary(self, recommendations, sport_stats=None, title="Value Bet Summary"):
        if not self.configured():
            raise ValueError("Missing TELEGRAM_TOKEN or TELEGRAM_CHAT_ID")

        sport_stats = sport_stats or {}
        grouped = {}
        for row in recommendations:
            grouped.setdefault(row["sport"], []).append(row)

        lines = [f"<b>{title}</b>"]
        for sport in sorted(set(grouped) | set(sport_stats)):
            lines.append(f"\n<b>{sport}</b>")
            rows = grouped.get(sport, [])
            if rows:
                for row in rows:
                    lines.append(
                        f"{row['match']} | {row['market_label']} | "
                        f"p={row['prob']:.2f} odds={row['odds']:.2f} "
                        f"ev={row['ev']:.2%} stake=${row['stake']:.2f}"
                    )
            else:
                processed = sport_stats.get(sport, {}).get("processed_events", 0)
                if processed:
                    lines.append(f"No qualifying picks from {processed} fetched events.")
                else:
                    lines.append("No odds returned.")

        message = "\n".join(lines)
        for start in range(0, len(message), 3500):
            self.send_alert(message[start:start + 3500])

    def send_bet_alert(self, sport, match, prediction, odds, ev, stake):
        message = (
            "<b>Value Bet Alert</b>\n"
            f"Sport: {sport}\n"
            f"Match: {match}\n"
            f"Prediction: {prediction:.2f}\n"
            f"Odds: {odds:.2f}\n"
            f"EV: {ev:.2%}\n"
            f"Stake: ${stake:.2f}"
        )
        self.send_alert(message)


if __name__ == "__main__":
    token = os.getenv("TELEGRAM_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    token_preview = f"{token[:8]}..." if token else "<missing>"
    print(f"Using token: {token_preview} and chat_id: {chat_id or '<missing>'}", flush=True)
    try:
        alert = TelegramAlert(token, chat_id)
        alert.send_alert("Test message from VPS!")
        print("Message sent. Check Telegram.", flush=True)
    except Exception as error:
        import traceback

        print(f"Failed to send message: {error}", flush=True)
        traceback.print_exc()
