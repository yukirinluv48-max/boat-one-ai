import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from picks import parse_boat1_odds, classify

SAMPLE = """data=
1
2.1\t14.0\t12.7
1.3\t～\t1.7
3.4\t6.7\t13.5\t10.1\t20.2\t25.0
1.0\t3.1\t1.7
選手A\t選手B
1.8\t～\t2.9\t3.1\t～\t5.2
"""


class PicksTest(unittest.TestCase):
    def test_parse_boat1_odds(self):
        odds = parse_boat1_odds(SAMPLE)
        self.assertEqual(odds, {'win': 3.4, 'place_low': 1.8, 'place_high': 2.9})

    def test_classify(self):
        cat, bets = classify({'win': 2.0, 'place_low': 1.8, 'place_high': 2.9}, 5)
        self.assertEqual(cat, 'place_only')
        self.assertEqual([b['type'] for b in bets], ['複勝'])
        cat, bets = classify({'win': 3.5, 'place_low': 1.2, 'place_high': 2.0}, 5)
        self.assertEqual(cat, 'win_only')
        self.assertEqual([b['type'] for b in bets], ['単勝'])
        cat, bets = classify({'win': 3.5, 'place_low': 1.8, 'place_high': 2.9}, 5)
        self.assertEqual(cat, 'both')
        self.assertEqual([b['type'] for b in bets], ['複勝'])  # 両方該当では単勝を買わない
        cat, bets = classify({'win': 3.5, 'place_low': 1.2, 'place_high': 2.0}, 1)
        self.assertEqual((cat, bets), (None, []))  # 桐生では単勝を買わない
        cat, bets = classify({'win': 1.5, 'place_low': 1.0, 'place_high': 1.5}, 5)
        self.assertEqual((cat, bets), (None, []))
        cat, bets = classify({'win': 2.0, 'place_low': 1.8, 'place_high': 2.9}, 5, rank_number=1)
        self.assertEqual(cat, 'tokusen_place')
        cat, bets = classify({'win': 3.5, 'place_low': 1.2, 'place_high': 2.0}, 5, rank_number=2)
        self.assertEqual(cat, 'tokusen_win')
        cat, bets = classify({'win': 2.0, 'place_low': 1.5, 'place_high': 2.3}, 5)
        self.assertEqual(cat, 'jun_place')

    def test_not_on_sale(self):
        self.assertIsNone(parse_boat1_odds('data=\n2\n'))
        self.assertIsNone(parse_boat1_odds(''))


if __name__ == '__main__':
    unittest.main()
