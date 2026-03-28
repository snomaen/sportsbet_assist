# Unit tests for staking and other modules

import unittest
from src.staking.kelly import KellyStaking

class TestStaking(unittest.TestCase):
    def test_kelly_calculation(self):
        kelly = KellyStaking.calculate_kelly(2.0, 0.6)
        self.assertAlmostEqual(kelly, 0.2, places=2)

    def test_half_kelly_stake(self):
        stake = KellyStaking.half_kelly_stake(1000, 2.0, 0.6)
        self.assertAlmostEqual(stake, 100, places=2)

    def test_half_kelly_stake_with_push(self):
        stake = KellyStaking.half_kelly_stake_with_push(1000, 2.0, 0.45, 0.20)
        self.assertAlmostEqual(stake, 50, places=2)

if __name__ == '__main__':
    unittest.main()
