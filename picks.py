"""人気薄1号艇ロジックの買い目・指定レースを生成する。

当日のレース一覧を Boatrace Open API から、発売中オッズを
BOATCAST のテキスト配信から取得し、条件を満たすレースを
docs/picks.json に書き出す。GitHub Actions で定期実行する想定。

条件（2026年54,543レースの最終オッズ検証で回収率100%超）:
- 複勝: 1号艇の複勝オッズ上限が2.5倍以上 → 複勝1号艇
- 単勝: 1号艇の単勝オッズが3.0倍以上 → 単勝1号艇

オッズは締切まで変動する。表示は取得時点のもので、購入前に
公式オッズで条件を満たしているか確認すること。利益保証はない。
"""
import datetime as dt
import json
import os
import pathlib
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent
JST = dt.timezone(dt.timedelta(hours=9))
PLACE_THRESHOLD = 2.5
WIN_THRESHOLD = 3.0
# 締切がこの時間以内のレースだけオッズを確認する（発売直後の薄いオッズを避ける）
HORIZON = dt.timedelta(hours=3)


def fetch_text(url):
    req = urllib.request.Request(url, headers={
        'User-Agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)',
        'Referer': 'https://race.boatcast.jp/',
    })
    with urllib.request.urlopen(req, timeout=20) as res:
        return res.read().decode('utf-8', errors='replace')


def fetch_json(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'BOAT-ONE-UI/1.0'})
    with urllib.request.urlopen(req, timeout=30) as res:
        return json.load(res)


def parse_boat1_odds(text):
    """BOATCAST od1 テキストから1号艇の単勝・複勝オッズを読む。

    形式: 1行目 'data='、2行目 状態（1=発売中）、5行目 単勝オッズ、
    8行目 複勝オッズ（下限・～・上限の繰り返し）。
    """
    lines = [line.split('\t') for line in text.strip().splitlines()]
    if len(lines) < 8 or lines[0][0] != 'data=' or lines[1][0] != '1':
        return None

    def odds(v):
        try:
            x = float(v)
        except (TypeError, ValueError):
            return None
        return x if x >= 1.0 else None

    return {
        'win': odds(lines[4][0]),
        'place_low': odds(lines[7][0]),
        'place_high': odds(lines[7][2]) if len(lines[7]) > 2 else None,
    }


# 単勝が効かない場（桐生・戸田・平和島）。2026年検証で単勝回収率が100%未満。
WIN_EXCLUDED_STADIUMS = (1, 2, 4)


def classify(odds, stadium_no, rank_number=None):
    """条件の重なり方と級別で分類し、買い目を決める。

    2026年54,543レースの検証:
    - 特選（本命×A級）: 複勝170.6% / 単勝178.1%
    - 複勝のみ該当: 複勝156.0%
    - 単勝のみ該当: 単勝133.7%
    - 準本命（複勝上限2.2〜2.5倍）: 複勝113.5%
    - 両方該当: 複勝111.9% / 単勝96.7%（単勝は買わない）
    """
    place_hit = odds['place_high'] is not None and odds['place_high'] >= PLACE_THRESHOLD
    win_hit = odds['win'] is not None and odds['win'] >= WIN_THRESHOLD
    place_bet = {'type': '複勝', 'boat': 1, 'odds_low': odds['place_low'],
                 'odds_high': odds['place_high']}
    win_bet = {'type': '単勝', 'boat': 1, 'odds': odds['win']}
    a_class = rank_number is not None and rank_number <= 2
    if place_hit and win_hit:
        return 'both', [place_bet]
    if place_hit:
        return ('tokusen_place' if a_class else 'place_only'), [place_bet]
    if win_hit:
        if stadium_no in WIN_EXCLUDED_STADIUMS:
            return None, []
        return ('tokusen_win' if a_class else 'win_only'), [win_bet]
    if odds['place_high'] is not None and odds['place_high'] >= 2.2:
        return 'jun_place', [place_bet]
    return None, []


def boatcast_odds_url(day, stadium, race):
    return (
        f'https://race.boatcast.jp/txt/{stadium:02d}/'
        f'bc_smt_od1_{day:%Y%m%d}_{stadium:02d}_{race:02d}.txt'
    )


STADIUMS = {1:'桐生',2:'戸田',3:'江戸川',4:'平和島',5:'多摩川',6:'浜名湖',7:'蒲郡',8:'常滑',9:'津',10:'三国',11:'びわこ',12:'住之江',13:'尼崎',14:'鳴門',15:'丸亀',16:'児島',17:'宮島',18:'徳山',19:'下関',20:'若松',21:'芦屋',22:'福岡',23:'唐津',24:'大村'}


def notify(title, body):
    """ntfy.sh 経由でスマホへ通知する（NTFY_TOPIC 未設定なら何もしない）。"""
    topics = [t.strip() for t in os.environ.get('NTFY_TOPIC', '').split(',') if t.strip()]
    if not topics:
        return False
    return all(_notify_one(topic, title, body) for topic in topics)


def _notify_one(topic, title, body):
    try:
        req = urllib.request.Request(
            f'https://ntfy.sh/{topic}',
            data=body.encode('utf-8'),
            headers={'Title': title.encode('utf-8').decode('latin-1', errors='ignore') if False else title,
                     'Priority': 'high', 'Tags': 'boat'},
            method='POST',
        )
        # Title ヘッダは ASCII のみのため、本文に件名を含める
        req.headers['Title'] = 'BOAT ONE AI'
        req.data = f'{title}\n{body}'.encode('utf-8')
        urllib.request.urlopen(req, timeout=10).read()
        return True
    except Exception:
        return False


RECORD_PATH = ROOT / 'docs' / 'record.json'


def load_record():
    try:
        return json.loads(RECORD_PATH.read_text(encoding='utf-8'))
    except Exception:
        return {'entries': []}


def settle(entry, doc):
    """結果データから1号艇の着順と払戻を入れる。確定していなければFalse。"""
    try:
        race = doc['programs']['stadiums'][str(entry['stadium_number'])]['races'][str(entry['race_number'])]
        result = race['result']
        place = int(result['racers']['1']['place_number'])
    except Exception:
        return False
    refunds = set(int(i) for i in (result.get('refunds') or []))

    def payout(kind):
        if 1 in refunds:
            return 100
        for e in result['payouts'].get(kind) or []:
            if e.get('combination') == '1' and isinstance(e.get('amount'), int):
                return e['amount']
        return 0

    entry['result_place'] = place
    if entry.get('notified_bets'):
        entry['bets'] = [dict(b) for b in entry['notified_bets']]
    for bet in entry['bets']:
        bet['payout'] = payout('place' if bet['type'] == '複勝' else 'win')
    entry['settled'] = True
    return True


def update_record(picks, now):
    """指定レースを実績記録に残し、締切を過ぎたものを精算する。

    締切前の間はオッズと分類を最新に更新するので、記録に残るのは
    締切に最も近い時点の判定になる。金額は100円均等で計算する。
    """
    record = load_record()
    entries = {e['id']: e for e in record['entries']}
    new_ids = [f"{p['day']}-{p['stadium_number']}-{p['race_number']}" for p in picks
               if f"{p['day']}-{p['stadium_number']}-{p['race_number']}" not in entries]
    for p in picks:
        entry_id = f"{p['day']}-{p['stadium_number']}-{p['race_number']}"
        prev = entries.get(entry_id) or {}
        entries[entry_id] = {
            'id': entry_id,
            'day': p['day'],
            'stadium_number': p['stadium_number'],
            'race_number': p['race_number'],
            'title': p['title'],
            'close_at': p['close_at'],
            'boat1_name': p['boat1_name'],
            'boat1_win_odds': p['boat1_win_odds'],
            'boat1_place_odds_low': p['boat1_place_odds_low'],
            'boat1_place_odds_high': p['boat1_place_odds_high'],
            'category': p['category'],
            'bets': [dict(b) for b in p['bets']],
            'recorded_at': now.isoformat(),
            'settled': False,
            'notified_close': prev.get('notified_close', False),
            'notified_at': prev.get('notified_at'),
            'notified_category': prev.get('notified_category'),
            'notified_bets': prev.get('notified_bets'),
            'first_win_odds': prev.get('first_win_odds', p['boat1_win_odds']),
            'first_place_odds_high': prev.get('first_place_odds_high', p['boat1_place_odds_high']),
        }
    for entry in entries.values():
        close = dt.datetime.fromisoformat(entry['close_at'])
        recorded = dt.datetime.fromisoformat(entry['recorded_at']) if entry.get('recorded_at') else None
        still_qualifying = recorded is not None and now - recorded <= dt.timedelta(minutes=15)
        if (not entry.get('settled') and not entry.get('notified_close') and still_qualifying
                and entry.get('category') in ('tokusen_place', 'tokusen_win')
                and now + dt.timedelta(minutes=4) < close <= now + dt.timedelta(minutes=7)):
            # 人気化対策: 締切直前に条件ぎりぎりまで下がっていたら通知しない
            bet_type = entry['bets'][0]['type'] if entry['bets'] else ''
            if bet_type == '単勝' and (entry.get('boat1_win_odds') or 0) < 8.0:
                continue
            if bet_type == '複勝' and (entry.get('boat1_place_odds_high') or 0) < 3.5:
                continue
            # 人気化の勢いが強いレースは見送り（初回判定から半分以下に下落）
            first = entry.get('first_win_odds') if bet_type == '単勝' else entry.get('first_place_odds_high')
            current = entry.get('boat1_win_odds') if bet_type == '単勝' else entry.get('boat1_place_odds_high')
            if first and current and current < first * 0.5:
                continue
            bets = '／'.join(b['type'] + '1号艇' for b in entry['bets'])
            label = {'tokusen_place': '★特選・複勝', 'tokusen_win': '★特選・単勝',
                     'place_only': '本命・複勝', 'win_only': '本命・単勝',
                     'jun_place': '準本命・複勝', 'both': '控えめ・複勝'}[entry['category']]
            if (entry.get('boat1_win_odds') or 0) >= 8 or (entry.get('boat1_place_odds_high') or 0) >= 5:
                label += ' 🔥大穴'
            cond = '単勝8.0倍以上' if bet_type == '単勝' else '複勝上限3.5倍以上'
            if notify(f"{label} 締切5分前 {STADIUMS.get(entry['stadium_number'], '')} {entry['race_number']}R",
                      f"買い目: {bets} {'1,000円' if bet_type=='単勝' else '500円'} 締切 {entry['close_at'][11:16]} 条件: {cond} 現在 単勝{entry.get('boat1_win_odds')}倍・複勝上限{entry.get('boat1_place_odds_high')}倍 条件を切っていたら見送り"):
                entry['notified_close'] = True
                entry['notified_at'] = now.isoformat()
                entry['notified_category'] = entry['category']
                entry['notified_bets'] = [dict(b) for b in entry['bets']]
    docs = {}
    for entry in entries.values():
        if entry.get('settled'):
            continue
        close = dt.datetime.fromisoformat(entry['close_at'])
        if close > now:
            continue
        day = entry['day']
        if day not in docs:
            try:
                if day == str(now.date()):
                    docs[day] = fetch_json('https://boatraceopenapi.github.io/api/v1/today.json')
                else:
                    d = dt.date.fromisoformat(day)
                    docs[day] = fetch_json(
                        f'https://boatraceopenapi.github.io/api/v1/{d.year}/{d:%Y%m%d}.json')
            except Exception:
                docs[day] = None
        if docs[day]:
            settle(entry, docs[day])
    record['entries'] = sorted(entries.values(), key=lambda e: e['close_at'], reverse=True)[:500]
    record['updated'] = now.isoformat()
    # 集計（100円均等・精算済みのみ）
    summary = {}
    for entry in record['entries']:
        if not entry.get('settled'):
            continue
        for key in ('total', entry['category']):
            s = summary.setdefault(key, {'bets': 0, 'hits': 0, 'spent': 0, 'paid': 0})
            for bet in entry['bets']:
                s['bets'] += 1
                s['hits'] += int(bet.get('payout', 0) > 0)
                s['spent'] += 100
                s['paid'] += bet.get('payout', 0)
    for s in summary.values():
        s['profit'] = s['paid'] - s['spent']
        s['roi'] = round(s['paid'] / s['spent'] * 100, 1) if s['spent'] else None
        s['hit_rate'] = round(s['hits'] / s['bets'] * 100, 1) if s['bets'] else None
    record['summary'] = summary
    RECORD_PATH.write_text(json.dumps(record, ensure_ascii=False, allow_nan=False), encoding='utf-8')
    return record


def collect(now=None):
    now = now or dt.datetime.now(JST)
    doc = fetch_json('https://boatraceopenapi.github.io/api/v1/today.json')
    picks = []
    checked = 0
    for stadium in doc['programs']['stadiums'].values():
        for race in stadium['races'].values():
            close = dt.datetime.fromisoformat(race['closed_at']).replace(tzinfo=JST)
            if close <= now or close - now > HORIZON:
                continue
            stadium_no = int(race['stadium_number'])
            race_no = int(race['race_number'])
            try:
                odds = parse_boat1_odds(fetch_text(boatcast_odds_url(close.date(), stadium_no, race_no)))
            except Exception:
                odds = None
            if not odds:
                continue
            checked += 1
            racer = (race.get('racers') or {}).get('1') or {}
            category, bets = classify(odds, stadium_no, racer.get('rank_number'))
            # 追い風スコア: 風3-5m / 相手最強の全国勝率<6.5 / 展示3位以内 / Fなし
            preview = race.get('preview') or {}
            racers = race.get('racers') or {}
            opp_nat = max(((racers.get(str(i)) or {}).get('national_win_rate') or 0) for i in range(2, 7))
            pv_racers = preview.get('racers') or {}
            exh1 = (pv_racers.get('1') or {}).get('exhibition_time')
            exh_rank = None
            if exh1:
                exh_rank = 1 + sum(1 for i in range(2, 7)
                                   if ((pv_racers.get(str(i)) or {}).get('exhibition_time') or 99) < exh1)
            wind = preview.get('wind_speed')
            oikaze = (int(wind is not None and 3 <= wind <= 5) + int(0 < opp_nat < 6.5)
                      + int(exh_rank is not None and exh_rank <= 3)
                      + int((racer.get('flying_count') or 0) == 0))
            if not bets:
                continue
            picks.append({
                'day': race['date'],
                'stadium_number': stadium_no,
                'race_number': race_no,
                'title': race.get('title') or '',
                'subtitle': race.get('subtitle') or '',
                'close_at': close.isoformat(),
                'boat1_name': racer.get('name') or '',
                'boat1_win_odds': odds['win'],
                'boat1_place_odds_low': odds['place_low'],
                'boat1_place_odds_high': odds['place_high'],
                'category': category,
                'oikaze': oikaze,
                'bets': bets,
                'official_odds_url': (
                    'https://www.boatrace.jp/owpc/pc/race/oddstf'
                    f"?hd={close:%Y%m%d}&jcd={stadium_no:02d}&rno={race_no}"
                ),
            })
    # 本命（複勝のみ・単勝のみ）を先に、両方該当は後に表示する
    rank = {'tokusen_place': 0, 'tokusen_win': 0, 'place_only': 1, 'win_only': 1, 'jun_place': 2, 'both': 3}
    picks.sort(key=lambda p: (rank.get(p['category'], 2), p['close_at']))
    return {
        'updated': now.isoformat(),
        'checked': checked,
        'horizon_hours': HORIZON.total_seconds() / 3600,
        'rules': [
            {'type': '複勝', 'condition': f'1号艇 複勝オッズ上限 {PLACE_THRESHOLD}倍以上'},
            {'type': '単勝', 'condition': f'1号艇 単勝オッズ {WIN_THRESHOLD}倍以上'},
        ],
        'picks': picks,
        'note': 'オッズは取得時点の発売中オッズで、締切まで変動します。購入前に公式オッズで条件を満たすか確認してください。複勝は売上が小さく、大きな金額では自分の購入でオッズが下がります。利益保証はありません。',
    }


def main():
    data = collect()
    update_record(data['picks'], dt.datetime.fromisoformat(data['updated']))
    target = ROOT / 'docs' / 'picks.json'
    target.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding='utf-8')
    print(f"checked={data['checked']} picks={len(data['picks'])}")
    for p in data['picks']:
        print(p['close_at'], p['stadium_number'], p['race_number'],
              [(b['type'], b.get('odds', b.get('odds_high'))) for b in p['bets']])


if __name__ == '__main__':
    main()
