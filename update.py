import datetime as dt, json, tempfile
from pathlib import Path
from core import run, download, demo_rows
from logic import evaluate
import argparse

p = argparse.ArgumentParser()
p.add_argument('--demo', action='store_true')
a = p.parse_args()
now = dt.datetime.now(dt.timezone(dt.timedelta(hours=9)))
end = now.date() - dt.timedelta(days=1)
# 人気薄1号艇ロジックの検証には件数が要るため過去365日を取得する。
# モデル検証は従来どおり直近30日分で行う。
rows, errors = (demo_rows(), []) if a.demo else download(end - dt.timedelta(days=364), end)
model_rows = rows if a.demo else [r for r in rows if r['day'] >= str(end - dt.timedelta(days=29))]
with tempfile.TemporaryDirectory() as tmp:
    report, history = run(model_rows, Path(tmp))
    data = {
        'mode': 'demo' if a.demo else 'historical',
        'updated': now.isoformat(),
        'errors': errors,
        'report': report,
        'history': history,
        'logic': evaluate(rows),
    }
    target = Path(__file__).parent / 'docs' / 'data.json'
    target.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding='utf-8')
