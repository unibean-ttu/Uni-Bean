"""Uni-Bean benchmark CLI. Evaluates response coverage; accuracy requires HUMAN labels.

python '06_測試驗證/執行問答評測.py'
python '06_測試驗證/執行問答評測.py' --score path/to/reviewed.csv
"""
import argparse
import csv
import sys
from datetime import datetime
from pathlib import Path

import httpx

HOME = Path(__file__).resolve().parent
FIELDS = ['類別', '問題', '身分', '適用學年度', '標準答案', '標準答案官方網址', '系統回答',
          '回答狀態', '引用網址', '人工判定', '備註']
PASS_VALUES = {'正確', 'correct', 'pass', '1'}
FAIL_VALUES = {'錯誤', 'incorrect', 'fail', '0'}
UNCERTAIN_VALUES = {'待核實', '無法判定', 'pending', ''}


def load(path):
    with path.open('r', encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def score(rows):
    positives = [r for r in rows if (r.get('人工判定') or '').strip().lower() in PASS_VALUES]
    negatives = [r for r in rows if (r.get('人工判定') or '').strip().lower() in FAIL_VALUES]
    total = len(rows)
    judged = len(positives) + len(negatives)
    print(f'測試題數：{total}，人工判定：{judged}，待核實：{total-judged}')
    if judged == 0:
        print('正式準確率：尚未測得。請由人工核對官方資料後填入「正確」或「錯誤」。')
        return
    print(f'已判定題目正確率：{len(positives)}/{judged} = {len(positives)/judged:.2%}')
    if judged < total:
        print('注意：尚有未判定題目，不能把上述數字宣稱為整體準確率。')
    else:
        print(f'全部題目正確率：{len(positives)/total:.2%}；98% 目標：{"達標" if len(positives)/total >= 0.98 else "未達標"}')
    print('提醒：題庫仍須涵蓋不同身分、年度、時效與拒答情境，並由人工獨立核對。')


def run(base, source, output, timeout):
    rows = load(source)
    with httpx.Client(base_url=base, timeout=timeout, trust_env=False) as client:
        for i, row in enumerate(rows, 1):
            question = (row.get('問題') or '').strip()
            if not question:
                continue
            print(f'[{i}/{len(rows)}] {question[:40]}')
            try:
                r = client.post('/api/chat', json={
                    'question': question, 'role': row.get('身分') or 'student', 'lang':'zh-TW', 'context': []})
                r.raise_for_status()
                data = r.json()
                # 人工評測應檢查使用者實際看到的重點版，不以隱藏的完整說明代替。
                row['系統回答'] = '\n'.join(filter(None, [data.get('summary') or data.get('answer',''),
                    *[f'• {point}' for point in data.get('key_points', [])], data.get('notice','')]))
                row['回答狀態'] = data.get('status','')
                row['引用網址'] = ' | '.join(s.get('url','') for s in data.get('sources', []))
            except (httpx.HTTPError, ValueError) as exc:
                row['回答狀態'] = 'ERROR'
                row['備註'] = (row.get('備註','') + ' ' + str(exc))[:300]
    with output.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(rows)
    print(f'\n已輸出人工核對表：{output}')
    score(rows)


def main():
    parser=argparse.ArgumentParser(description='Uni-Bean 官方問答評測：不會捏造正確率')
    parser.add_argument('--input', type=Path, default=HOME/'校務問答評測題庫_待核實.csv')
    parser.add_argument('--score', type=Path, help='僅統計填寫人工判定的既有 CSV，不連線')
    parser.add_argument('--base', default='http://127.0.0.1:8000')
    parser.add_argument('--timeout', type=float, default=150)
    args=parser.parse_args()
    if args.score:
        score(load(args.score))
    else:
        output=HOME/('問答評測結果_'+datetime.now().strftime('%Y%m%d_%H%M%S')+'.csv')
        run(args.base,args.input,output,args.timeout)

if __name__ == '__main__':
    main()
