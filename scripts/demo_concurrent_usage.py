"""동시 출고 시연 스크립트 (표준 라이브러리만 사용).

시연용 식재료를 새로 만들고 200g을 입고한 뒤, 150g 출고 요청 2건을 동시에 보낸다.
기대 결과: 1건은 201(성공), 1건은 409(재고 부족). 최종 재고 50g, 정합성 불일치 0건.

사용법 (로컬 Docker 실행 중):
  python scripts/demo_concurrent_usage.py --user demo_staff
  python scripts/demo_concurrent_usage.py --api https://freshstock-api.onrender.com --user 아이디
비밀번호는 실행 중에 입력받는다(환경변수 FRESHSTOCK_PASSWORD가 있으면 그 값을 쓴다). 실행할 때마다 '동시성시연-시각' 이름의 재료가 하나 생긴다.
"""
import argparse
import getpass
import json
import os
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import date, timedelta


def call(api, method, path, token=None, body=None, headers=None):
    req = urllib.request.Request(api + path, method=method, data=json.dumps(body).encode() if body is not None else None)
    req.add_header('Content-Type', 'application/json')
    if token:
        req.add_header('Authorization', 'Bearer ' + token)
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read().decode() or 'null')
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode() or 'null')


def main():
    ap = argparse.ArgumentParser(description='FreshStock 동시 출고 시연')
    ap.add_argument('--api', default='http://localhost:8000')
    ap.add_argument('--user', required=True)
    ap.add_argument('--stock', type=float, default=200)
    ap.add_argument('--amount', type=float, default=150)
    args = ap.parse_args()
    api = args.api.rstrip('/')

    status, login = call(api, 'POST', '/api/auth/login', body={'username': args.user, 'password': os.environ.get('FRESHSTOCK_PASSWORD') or getpass.getpass('비밀번호: ')})
    if status != 200:
        raise SystemExit(f'로그인 실패 ({status}): {login}')
    token = login['token']

    status, storage = call(api, 'GET', '/api/storage', token)
    if status != 200 or not storage['locations']:
        raise SystemExit('보관 위치가 없습니다. 먼저 보관 위치를 등록하세요.')
    location = storage['locations'][0]['name']

    name = '동시성시연-' + time.strftime('%H%M%S')
    status, ing = call(api, 'POST', '/api/ingredients', token, {'name': name, 'unit': 'g', 'threshold': 0})
    if status != 201:
        raise SystemExit(f'재료 등록 실패 ({status}): {ing}')
    status, body = call(api, 'POST', f"/api/ingredients/{ing['id']}/receipts", token,
                        {'amount': args.stock, 'expires_on': (date.today() + timedelta(days=7)).isoformat(), 'location': location},
                        {'Idempotency-Key': str(uuid.uuid4())})
    if status != 200:
        raise SystemExit(f'입고 실패 ({status}): {body}')
    print(f'[준비] {name}: {args.stock:g}g 입고 (위치 {location})')
    print(f'[실행] {args.amount:g}g 출고 요청 2건을 동시에 보냅니다 (요청 키는 서로 다름)')

    barrier = threading.Barrier(2)
    results = [None, None]

    def worker(i):
        barrier.wait()  # 두 스레드가 같은 순간에 요청을 보내도록 맞춘다
        results[i] = call(api, 'POST', '/api/usages', token,
                          {'ingredient_id': ing['id'], 'amount': args.amount, 'policy': 'FIFO', 'note': f'동시성 시연 {i + 1}'},
                          {'Idempotency-Key': str(uuid.uuid4())})

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    for i, (status, body) in enumerate(results, 1):
        detail = f"출고 ID {body['id']}" if status == 201 else body.get('detail')
        print(f'  요청 {i}: {status} {"성공" if status == 201 else "거부"} - {detail}')

    status, rows = call(api, 'GET', '/api/ingredients', token)
    row = next(r for r in rows if r['id'] == ing['id'])
    status, check = call(api, 'GET', '/api/reports/stock-consistency', token)
    ok = sorted(s for s, _ in results) == [201, 409]
    print(f"[결과] 최종 재고 {float(row['stock']):g}g, 정합성 불일치 {check['mismatch_count']}건 -> {'기대대로 1건만 성공' if ok else '기대와 다름'}")


if __name__ == '__main__':
    main()
