import datetime as dt
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from logic import evaluate


def row(day, race, win_odds, place_high, win_pay, place_pay, refunds=()):
    stamp = dt.datetime.fromisoformat(day + ' 10:00:00')
    return {
        'id': f'{day}-1-{race}', 'day': day, 'stamp': stamp,
        'stadium_number': 1, 'race_number': race, 'title': '',
        'refunds': set(refunds),
        'boat1_win_odds': win_odds, 'boat1_place_odds_high': place_high,
        'boat1_win_payout': win_pay, 'boat1_place_payout': place_pay,
    }


class LogicTest(unittest.TestCase):
    def test_rules_and_refund(self):
        rows = [
            row('2026-01-01', 1, 3.5, 2.6, 350, 200),   # 両条件該当・的中
            row('2026-01-01', 2, 3.0, 2.5, 0, 0),       # 両条件該当・外れ
            row('2026-01-02', 1, 2.9, 2.4, 290, 180),   # 条件外
            row('2026-01-02', 2, 4.0, 3.0, 0, 0, refunds=(0,)),  # 返還
            row('2026-01-03', 1, None, None, 0, 0),     # オッズなし
        ]
        result = evaluate(rows)
        self.assertEqual(result['races'], 5)
        place, win = result['rules']
        self.assertEqual(place['bets'], 3)
        self.assertEqual(place['paid'], 200 + 0 + 100)
        self.assertEqual(place['roi'], 100.0)
        self.assertEqual(win['bets'], 3)
        self.assertEqual(win['paid'], 350 + 0 + 100)
        self.assertEqual(win['roi'], 150.0)
        self.assertEqual([m['month'] for m in win['monthly']], ['2026-01'])
        self.assertTrue(all(t['bets'] <= win['bets'] for t in win['thresholds'] if t['threshold'] >= 3.0))


if __name__ == '__main__':
    unittest.main()
