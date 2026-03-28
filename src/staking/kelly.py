# Kelly criterion staking

class KellyStaking:
    @staticmethod
    def calculate_kelly(odds, prob):
        # Kelly fraction
        if odds <= 1:
            return 0
        kelly = (odds * prob - 1) / (odds - 1)
        return max(0, kelly)

    @staticmethod
    def calculate_kelly_with_push(odds, win_prob, push_prob=0.0):
        if odds <= 1:
            return 0
        net_odds = odds - 1
        lose_prob = max(0.0, 1.0 - float(win_prob) - float(push_prob))
        kelly = ((net_odds * float(win_prob)) - lose_prob) / net_odds
        return max(0, kelly)

    @staticmethod
    def half_kelly_stake(bankroll, odds, prob):
        kelly = KellyStaking.calculate_kelly(odds, prob)
        return bankroll * (kelly * 0.5)

    @staticmethod
    def half_kelly_stake_with_push(bankroll, odds, win_prob, push_prob=0.0):
        kelly = KellyStaking.calculate_kelly_with_push(odds, win_prob, push_prob)
        return bankroll * (kelly * 0.5)
