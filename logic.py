"""人気薄1号艇ロジックの過去検証。

2026年全54,543レースの最終オッズ検証で見つかった市場の歪み:
1号艇が人気薄（単勝オッズが高い／複勝オッズ上限が高い）レースでは、
市場が1コースの優位を過小評価しており、1号艇の単勝・複勝の回収率が
100%を超えた。ここでは取得済みデータ全体で同じ判定を再計算する。

注意: 判定に使うオッズは記録された最終オッズ。実際に買う場合は
締切直前オッズで判定することになり、対象レースは多少変わる。
複勝は売上が小さい券種で、購入金額が大きいと自分の購入で
オッズが下がる。利益を保証するものではない。
"""

RULES = (
    {
        'id': 'place',
        'name': '複勝：1号艇オッズ上限 2.5倍以上',
        'odds_key': 'boat1_place_odds_high',
        'payout_key': 'boat1_place_payout',
        'threshold': 2.5,
    },
    {
        'id': 'win',
        'name': '単勝：1号艇オッズ 3.0倍以上',
        'odds_key': 'boat1_win_odds',
        'payout_key': 'boat1_win_payout',
        'threshold': 3.0,
    },
)

# 閾値を強めた場合の感度表
THRESHOLDS = {
    'place': (1.8, 2.0, 2.2, 2.5, 3.0),
    'win': (2.0, 2.5, 3.0, 3.5, 4.0, 5.0),
}


def _stats(bets, unit):
    spent = unit * len(bets)
    paid = sum(b['payout'] for b in bets)
    hits = sum(1 for b in bets if b.get('hit'))
    return {
        'bets': len(bets),
        'hits': hits,
        'hit_rate': round(hits / len(bets) * 100, 1) if bets else None,
        'spent': spent,
        'paid': paid,
        'profit': paid - spent,
        'roi': round(paid / spent * 100, 1) if spent else None,
    }


def _qualifying(rows, rule, threshold, unit):
    bets = []
    for r in rows:
        odds = r.get(rule['odds_key'])
        payout = r.get(rule['payout_key'])
        if odds is None or payout is None or odds < threshold:
            continue
        # 返還欠場の場合は購入額が戻る（的中には数えない）
        refunded = 0 in (r.get('refunds') or set())
        if refunded:
            payout = unit
        bets.append({
            'race_id': r['id'],
            'day': r['day'],
            'close_at': str(r['stamp']),
            'stadium_number': r.get('stadium_number'),
            'race_number': r.get('race_number'),
            'title': r.get('title') or '',
            'odds': odds,
            'payout': int(payout),
            'hit': bool(payout > 0 and not refunded),
        })
    return bets


def evaluate(rows, unit=100):
    """取得済み全レースで人気薄1号艇ロジックを検証する。"""
    rows = sorted({r['id']: r for r in rows}.values(), key=lambda r: (r['stamp'], r['id']))
    days = sorted({r['day'] for r in rows})
    result = {
        'unit': unit,
        'races': len(rows),
        'period': {'from': days[0], 'to': days[-1]} if days else None,
        'rules': [],
        'note': '判定オッズは記録された最終オッズ。実際に買う場合は締切直前オッズで判定するため対象は多少変わります。複勝は売上が小さく、大きな金額では自分の購入でオッズが下がります。利益保証はありません。',
    }
    # 条件の重なり方による分類（両方該当は単勝が96.7%で買わない）
    def hit(r, key, th):
        v = r.get(key)
        return v is not None and v >= th
    categories = []
    for cat_id, name, cond, rule in (
        ('tokusen_place', '特選：複勝のみ該当×A級 → 複勝',
         lambda r: hit(r, 'boat1_place_odds_high', 2.5) and not hit(r, 'boat1_win_odds', 3.0) and r['x'][0, 8] <= 2, RULES[0]),
        ('tokusen_win', '特選：単勝のみ該当×A級 → 単勝',
         lambda r: hit(r, 'boat1_win_odds', 3.0) and not hit(r, 'boat1_place_odds_high', 2.5) and r['x'][0, 8] <= 2, RULES[1]),
        ('jun_place', '準本命：複勝上限2.2〜2.5倍 → 複勝',
         lambda r: 2.2 <= (r.get('boat1_place_odds_high') or 0) < 2.5 and not hit(r, 'boat1_win_odds', 3.0), RULES[0]),
        ('place_only', '複勝のみ該当 → 複勝',
         lambda r: hit(r, 'boat1_place_odds_high', 2.5) and not hit(r, 'boat1_win_odds', 3.0), RULES[0]),
        ('win_only', '単勝のみ該当 → 単勝',
         lambda r: hit(r, 'boat1_win_odds', 3.0) and not hit(r, 'boat1_place_odds_high', 2.5), RULES[1]),
        ('both_place', '両方該当 → 複勝のみ',
         lambda r: hit(r, 'boat1_place_odds_high', 2.5) and hit(r, 'boat1_win_odds', 3.0), RULES[0]),
        ('both_win', '両方該当 → 単勝（買わない）',
         lambda r: hit(r, 'boat1_place_odds_high', 2.5) and hit(r, 'boat1_win_odds', 3.0), RULES[1]),
    ):
        bets = _qualifying([r for r in rows if cond(r)], rule, 0, unit)
        categories.append({'id': cat_id, 'name': name, **_stats(bets, unit)})
    result['categories'] = categories
    for rule in RULES:
        bets = _qualifying(rows, rule, rule['threshold'], unit)
        monthly = []
        for month in sorted({b['day'][:7] for b in bets}):
            mb = [b for b in bets if b['day'][:7] == month]
            monthly.append({'month': month, **_stats(mb, unit)})
        result['rules'].append({
            'id': rule['id'],
            'name': rule['name'],
            'threshold': rule['threshold'],
            **_stats(bets, unit),
            'monthly': monthly,
            'thresholds': [
                {'threshold': th, **_stats(_qualifying(rows, rule, th, unit), unit)}
                for th in THRESHOLDS[rule['id']]
            ],
            'recent': bets[-50:][::-1],
        })
    return result
