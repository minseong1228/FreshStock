"""실행 중 중단·롤백 시연 스크립트 (표준 라이브러리만 사용, Docker 실행 중일 때).

1) psql 세션이 트랜잭션을 열고 양파 1000g을 차감한 채 COMMIT 없이 멈춘다.
2) 그동안 웹 API로 양파 500g 출고를 보낸다. 같은 재료 행이 잠겨 있어 기다린다.
3) psql 세션을 pg_terminate_backend로 강제 종료한다.
기대 결과: 1000g 차감은 전부 롤백되고, 기다리던 500g 출고만 반영된다. 정합성 불일치 0건.

사용법: python scripts/demo_rollback.py --user demo_staff
비밀번호는 실행 중에 입력받는다(환경변수 FRESHSTOCK_PASSWORD가 있으면 그 값을 쓴다).
"""
import argparse
import getpass
import os
import subprocess
import threading
import time
import uuid
from pathlib import Path

from demo_concurrent_usage import call

ROOT = Path(__file__).resolve().parents[1]
APP = 'freshstock_rollback_demo'


def psql(*args):
    return ['docker', 'compose', 'exec', '-T', 'db', 'psql', '-U', 'freshstock', '-d', 'freshstock', '-v', 'ON_ERROR_STOP=1', *args]


def query(sql):
    return subprocess.run(psql('-At', '-c', sql), cwd=ROOT, check=True, capture_output=True, text=True, encoding='utf-8').stdout.strip()


def wait_for(sql, message):
    for _ in range(50):
        if query(sql) == '1':
            return
        time.sleep(0.2)
    raise SystemExit(message)


def main():
    ap = argparse.ArgumentParser(description='FreshStock 중단·롤백 시연')
    ap.add_argument('--api', default='http://localhost:8000')
    ap.add_argument('--user', required=True)
    args = ap.parse_args()
    password = os.environ.get('FRESHSTOCK_PASSWORD') or getpass.getpass('비밀번호: ')
    status, login = call(args.api, 'POST', '/api/auth/login', body={'username': args.user, 'password': password})
    if status != 200:
        raise SystemExit(f'로그인 실패 ({status}): {login}')
    token = login['token']
    status, rows = call(args.api, 'GET', '/api/ingredients', token)
    onion = next((r for r in rows if r['name'] == '양파'), None)
    if not onion or float(onion['usable_stock']) < 1000:
        raise SystemExit('양파 재고가 1000g 이상이어야 합니다. docker compose down -v 후 다시 시작하세요.')
    ing, before = int(onion['id']), float(onion['stock'])
    print(f'[준비] 양파 재고 {before:g}g')

    session = subprocess.Popen(psql(), cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, encoding='utf-8')
    result = {}
    worker = None
    try:
        session.stdin.write(f"""SET application_name='{APP}';
BEGIN;
SELECT id FROM ingredients WHERE id={ing} FOR UPDATE;
UPDATE ingredients SET stock=stock-1000 WHERE id={ing};
UPDATE inventory_lots SET remaining=remaining-1000
 WHERE id=(SELECT id FROM inventory_lots WHERE ingredient_id={ing} AND remaining>=1000 ORDER BY id LIMIT 1);
""")
        session.stdin.flush()
        wait_for(f"SELECT count(*) FROM pg_stat_activity WHERE application_name='{APP}' AND state='idle in transaction' AND query LIKE 'UPDATE inventory_lots%'",
                 '트랜잭션 준비에 실패했습니다.')
        print('[실행] 세션 A: 1000g 차감 후 COMMIT 없이 대기')

        def use():
            result['usage'] = call(args.api, 'POST', '/api/usages', token,
                                   {'ingredient_id': ing, 'amount': 500, 'policy': 'FIFO', 'note': '롤백 시연'},
                                   {'Idempotency-Key': str(uuid.uuid4())})
        worker = threading.Thread(target=use)
        worker.start()
        wait_for("SELECT (count(*)>0)::int FROM pg_stat_activity WHERE wait_event_type='Lock'", '출고 요청이 잠금을 기다리지 않습니다.')
        print('[실행] 요청 B: 500g 출고 -> 행 잠금 때문에 대기 중')
    finally:
        query(f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE application_name='{APP}'")
        _, err = session.communicate('SELECT 1;\n', timeout=20)
    print('[중단] 세션 A 강제 종료:', next((line for line in err.splitlines() if 'FATAL' in line), '연결 끊김'))
    worker.join()
    print(f"[결과] 요청 B 응답 {result['usage'][0]}")
    after = float(query(f'SELECT stock FROM ingredients WHERE id={ing}'))
    _, check = call(args.api, 'GET', '/api/reports/stock-consistency', token)
    ok = result['usage'][0] == 201 and after == before - 500 and check['mismatch_count'] == 0
    print(f"[결과] 양파 재고 {before:g}g -> {after:g}g, 정합성 불일치 {check['mismatch_count']}건 -> {'1000g 차감은 롤백되고 500g 출고만 반영' if ok else '기대와 다름'}")
    raise SystemExit(0 if ok else 1)


if __name__ == '__main__':
    main()
