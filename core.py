from quality import assess
from comparison import compare
import csv, datetime as dt, itertools, json, math, pathlib, time, urllib.request, urllib.error
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier

ROOT = pathlib.Path(__file__).resolve().parent
KEYS = list(itertools.permutations(range(6), 3))
FIELDS = (
    'national_win_rate','local_win_rate','national_top_2_percent','local_top_2_percent',
    'motor_top_2_percent','boat_top_2_percent','average_start_timing','rank_number',
    'flying_count','late_count'
)
PRE = ('course_number','exhibition_time','start_timing','tilt_adjustment')

def num(v):
    try:
        x = float(v)
        return x if math.isfinite(x) else np.nan
    except (ValueError, TypeError):
        return np.nan

def extract(doc):
    for s in doc['programs']['stadiums'].values():
        for r in s['races'].values():
            try:
                racers = r['racers']
                pv = r['preview']
                res = r['result']
                payouts = res['payouts']['trifecta']
                ranks = res['racers']
                if set(racers) != set('123456') or set(ranks) != set('123456') or len(payouts) != 1 or payouts[0]['label'] is not None:
                    continue
                order = tuple(sorted(range(6), key=lambda i: int(ranks[str(i+1)]['place_number'])))
                if [int(ranks[str(i+1)]['place_number']) for i in order[:3]] != [1, 2, 3]:
                    continue
                payout = payouts[0]
                combo = tuple(int(x)-1 for x in payout['combination'].split('-'))
                if combo != order[:3] or not isinstance(payout['amount'], int) or payout['amount'] <= 0:
                    continue
                stamp = dt.datetime.fromisoformat(r['closed_at'])
                day = str(stamp.date())
                if day != r['date']:
                    continue
                x = []
                for i in range(6):
                    a = racers[str(i+1)]
                    b = (pv.get('racers') or {}).get(str(i+1)) or {}
                    x.append([
                        i+1,
                        *[num(a.get(k)) for k in FIELDS],
                        *[num(b.get(k)) for k in PRE],
                        *[num(pv.get(k)) for k in ('wind_speed', 'wave_height', 'wind_direction_number')],
                        num(r['stadium_number']), num(r['race_number'])
                    ])
                x = np.array(x, dtype=float)
                odds = r.get('odds') or {}
                tri = odds.get('trifecta') or {}
                o = np.array([
                    num(((tri.get(str(a+1)) or {}).get(str(b+1)) or {}).get(str(c+1)))
                    for a, b, c in KEYS
                ])
                # 人気薄1号艇ロジック用: 1号艇の単勝・複勝オッズと払戻
                def boat1_payout(kind):
                    for e in res['payouts'].get(kind) or []:
                        if e.get('combination') == '1' and isinstance(e.get('amount'), int):
                            return e['amount']
                    return 0
                place_odds = (odds.get('place') or {}).get('1') or {}
                win_odds = num((odds.get('win') or {}).get('1'))
                place_high = num(place_odds.get('upper_limit'))
                place_low = num(place_odds.get('lower_limit'))
                yield dict(
                    day=day, stamp=stamp, id=f"{day}-{r['stadium_number']}-{r['race_number']}",
                    stadium_number=int(r['stadium_number']), race_number=int(r['race_number']),
                    title=r.get('title') or '', x=x, order=order, amount=payout['amount'],
                    refunds=set(int(i)-1 for i in (res.get('refunds') or [])), odds=o,
                    boat1_win_odds=float(win_odds) if np.isfinite(win_odds) and win_odds > 0 else None,
                    boat1_place_odds_low=float(place_low) if np.isfinite(place_low) and place_low > 0 else None,
                    boat1_place_odds_high=float(place_high) if np.isfinite(place_high) and place_high > 0 else None,
                    boat1_win_payout=boat1_payout('win'),
                    boat1_place_payout=boat1_payout('place'),
                )
            except Exception:
                continue

def probs(model, x):
    w = np.maximum(model.predict_proba(x)[:, 1], 1e-8)
    w = w / w.sum()
    p = np.array([
        w[a] * w[b] / max(1 - w[a], 1e-12) * w[c] / max(1 - w[a] - w[b], 1e-12)
        for a, b, c in KEYS
    ])
    return p / p.sum()

def run(rows, out_dir, bank=10000, day_limit=3000, unit=100):
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = sorted({r['id']: r for r in rows}.values(), key=lambda r: (r['stamp'], r['id']))
    days = sorted({r['day'] for r in rows})
    if len(days) < 3:
        raise RuntimeError('最低3日分の有効なデータが必要です')
    cut = days[max(1, int(len(days) * 0.7))]
    train = [r for r in rows if r['day'] < cut]
    test = [r for r in rows if r['day'] >= cut]
    if len(train) < 30:
        raise RuntimeError('学習用30レース以上が必要です')
    model = HistGradientBoostingClassifier(max_iter=80, max_leaf_nodes=15, l2_regularization=2, random_state=42)

    def fit(rs):
        model.fit(
            np.concatenate([r['x'] for r in rs]),
            np.concatenate([[int(i == r['order'][0]) for i in range(6)] for r in rs])
        )

    fit(train)
    balance = bank
    peak = balance
    draw = 0
    spent = paid = hits = streak = worst = 0
    flat_spent = flat_paid = flat_hits = 0
    bets_placed = 0
    depleted_at = None
    loss = base = market = 0.0
    market_n = 0
    daily = 0
    last = ''
    history = []
    train_day = cut
    for r in test:
        if r['day'] != last:
            if last and (dt.date.fromisoformat(r['day']) - dt.date.fromisoformat(train_day)).days >= 7:
                fit(train + [z for z in test if z['day'] < r['day']])
                train_day = r['day']
            last = r['day']
            daily = 0
        p = probs(model, r['x'])
        target = KEYS.index(r['order'][:3])
        loss -= math.log(max(p[target], 1e-15))
        base += math.log(120)
        o = r['odds']
        valid = np.isfinite(o).all() and (o > 0).all()
        if valid:
            q = 1 / o
            q /= q.sum()
            market -= math.log(q[target])
            market_n += 1
        k = int(np.argmax(p))
        # Hypothetical flat stake on every test race: the unbiased headline ROI.
        # The bankroll simulation below stops at the daily cap / when funds run
        # out, so its ROI only covers the races it actually bet on.
        flat_ret = unit if any(i in r['refunds'] for i in KEYS[k]) else (r['amount'] if k == target else 0)
        flat_spent += unit
        flat_paid += flat_ret
        flat_hits += int(k == target)
        if balance < unit:
            cost, bet_reason = 0, 'insufficient_balance'
            if depleted_at is None:
                depleted_at = str(r['stamp'])
        elif daily + unit > day_limit:
            cost, bet_reason = 0, 'daily_limit'
        else:
            cost, bet_reason = unit, 'placed'
        ret = 0
        if cost:
            bets_placed += 1
            daily += cost
            spent += cost
            if any(i in r['refunds'] for i in KEYS[k]):
                ret = unit
            elif k == target:
                ret = r['amount']
                hits += 1
                streak = 0
            else:
                streak += 1
                worst = max(streak, worst)
            paid += ret
            balance += ret - cost
            peak = max(peak, balance)
            draw = max(draw, peak - balance)
        history.append({
            'race_id': r['id'], 'close_at': str(r['stamp']),
            'stadium_number': r.get('stadium_number'), 'race_number': r.get('race_number'),
            'title': r.get('title') or '',
            'predicted_prob': round(float(p[target]), 8),
            'bet': cost, 'bet_reason': bet_reason, 'payback': ret,
            'flat_payback': flat_ret, 'balance': balance,
            'pick_probability': round(float(p[k]), 8), 'pick_odds': float(o[k]) if np.isfinite(o[k]) and o[k]>0 else None,
            'expected_return': round(float(p[k]*o[k]), 8) if np.isfinite(o[k]) and o[k]>0 else None,
            'pick': '-'.join(str(i+1) for i in KEYS[k]), 'result': '-'.join(str(i+1) for i in r['order'][:3])
        })
    report = {
        'train': len(train), 'test': len(test), 'test_start': cut,
        'logloss': round(loss / len(test), 6), 'uniform_logloss': round(base / len(test), 6),
        'market_logloss': round(market / market_n, 6) if market_n else None,
        'market_count': market_n, 'spent': spent, 'paid': paid,
        'roi': round(paid / spent * 100, 6) if spent else None,
        'balance': balance, 'drawdown': draw, 'max_losing_streak': worst,
        'hits': hits, 'profit': balance - bank, 'bank': bank, 'day_limit': day_limit, 'unit': unit,
        'bets_placed': bets_placed, 'depleted_at': depleted_at,
        'flat': {
            'races': len(test), 'spent': flat_spent, 'paid': flat_paid,
            'roi': round(flat_paid / flat_spent * 100, 6) if flat_spent else None,
            'hits': flat_hits,
            'hit_rate': round(flat_hits / len(test) * 100, 6) if test else None,
        },
        'settlement_note': '締切順・即時精算を仮定した過去検証。オッズ時刻不明のため市場比較のみ。'
    }
    report['quality'] = assess(history)
    report['comparison'] = compare(train,test)
    (out_dir / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    with (out_dir / 'history.csv').open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=['race_id','close_at','stadium_number','race_number','title','predicted_prob','bet','bet_reason','payback','flat_payback','balance','pick','result','pick_probability','pick_odds','expected_return'])
        w.writeheader()
        w.writerows(history)
    return report, history

def fetch(url):
    error = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'BOAT-ONE-UI/1.0'}), timeout=20) as response:
                return json.load(response)
        except Exception as e:
            error = e
            if isinstance(e, urllib.error.HTTPError) and e.code == 404:
                raise
            if attempt < 2:
                time.sleep(2 ** attempt)
    raise error

def download(start, end):
    cache = ROOT / 'data'
    cache.mkdir(exist_ok=True)
    rows = []
    failures = []
    day = start
    while day <= end:
        d = day.strftime('%Y%m%d')
        path = cache / (d + '.json')
        url = f'https://turnmark.github.io/api/v1/{day.year}/{d}.json'
        try:
            if path.exists():
                doc = json.loads(path.read_text(encoding='utf-8'))
            else:
                doc = fetch(url)
                tmp = path.with_suffix('.tmp')
                tmp.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
                tmp.replace(path)
            rows.extend(list(extract(doc)))
        except Exception as e:
            failures.append([d, str(e)])
        day += dt.timedelta(days=1)
    (ROOT / 'download_errors.json').write_text(json.dumps(failures, ensure_ascii=False, indent=2), encoding='utf-8')
    return rows, failures

def demo_rows():
    rng = np.random.default_rng(42)
    rows = []
    for day in range(10):
        for j in range(40):
            x = rng.normal(size=(6, 20))
            x[:, 0] = np.arange(1, 7)
            order = tuple(np.argsort(x[:, 1] - x[:, 0] / 2)[::-1])
            stamp = dt.datetime(2026, 1, 1) + dt.timedelta(days=day, minutes=j)
            rows.append(dict(
                day=str(stamp.date()), stamp=stamp, id=f'{day}-{j}', stadium_number=1, race_number=j % 12 + 1, title='デモ', x=x, order=order,
                amount=int(300 + abs(x[order[0], 1]) * 800), refunds=set(), odds=np.full(120, np.nan),
                boat1_win_odds=float(1 + abs(x[0, 1]) * 2),
                boat1_place_odds_low=1.0, boat1_place_odds_high=float(1 + abs(x[0, 1])),
                boat1_win_payout=300 if order[0] == 0 else 0,
                boat1_place_payout=150 if 0 in order[:2] else 0,
            ))
    return rows
