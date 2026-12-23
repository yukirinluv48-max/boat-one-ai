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


def boatcast_odds_url(day, stadium, race):
    return (
        f'https://race.boatcast.jp/txt/{stadium:02d}/'
        f'bc_smt_od1_{day:%Y%m%d}_{stadium:02d}_{race:02d}.txt'
    )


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
            bets = []
            if odds['place_high'] is not None and odds['place_high'] >= PLACE_THRESHOLD:
                bets.append({'type': '複勝', 'boat': 1, 'odds_low': odds['place_low'],
                             'odds_high': odds['place_high']})
            if odds['win'] is not None and odds['win'] >= WIN_THRESHOLD:
                bets.append({'type': '単勝', 'boat': 1, 'odds': odds['win']})
            if not bets:
                continue
            racer = (race.get('racers') or {}).get('1') or {}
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
                'bets': bets,
                'official_odds_url': (
                    'https://www.boatrace.jp/owpc/pc/race/oddstf'
                    f"?hd={close:%Y%m%d}&jcd={stadium_no:02d}&rno={race_no}"
                ),
            })
    picks.sort(key=lambda p: p['close_at'])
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
    target = ROOT / 'docs' / 'picks.json'
    target.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding='utf-8')
    print(f"checked={data['checked']} picks={len(data['picks'])}")
    for p in data['picks']:
        print(p['close_at'], p['stadium_number'], p['race_number'],
              [(b['type'], b.get('odds', b.get('odds_high'))) for b in p['bets']])


if __name__ == '__main__':
    main()
