import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from picks import parse_boat1_odds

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

    def test_not_on_sale(self):
        self.assertIsNone(parse_boat1_odds('data=\n2\n'))
        self.assertIsNone(parse_boat1_odds(''))


if __name__ == '__main__':
    unittest.main()
