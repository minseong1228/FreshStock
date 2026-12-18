"""FreshStock 명세서(xlsx) 생성 스크립트.

사용법: python docs/make_spec.py [출력 경로]
기본 출력: docs/FreshStock_spec.xlsx
backend/fresh_main.py를 읽어 함수 원형과 SQL 문을 소스 순서대로 추출한다.
필요 패키지: openpyxl
"""
import ast
import re
import sys
from pathlib import Path
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

root = Path(__file__).resolve().parents[1]
out = Path(sys.argv[1]) if len(sys.argv) > 1 else root / 'docs/FreshStock_spec.xlsx'
source = (root / 'backend/fresh_main.py').read_text(encoding='utf-8')
tree = ast.parse(source)
nodes = {n.name: n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
classes = {n.name for n in tree.body if isinstance(n, ast.ClassDef)}
OWNER = '이민성'
TEST_DATE = '2026-12-18'
MEASURE = '측정(2026-12-16, PostgreSQL 16, 재료 208·로트 2만·변동 3만·출고 1만 건)'

# 요구사항: (이름, 상세 설명(업무 규칙), 관련 시나리오, 기능 입력, 기능 출력)
requirements = [
    ('식재료 등록', '이름·단위·부족 기준을 등록한다. 이름은 UNIQUE이며 같은 이름은 409, 공백 이름은 422로 거부한다.', 'SC-01', '이름, 단위, 부족 기준', '등록된 식재료'),
    ('입고 처리', '양수 수량, 오늘 이후 유통기한, 등록된 보관 위치로 로트를 만들고 총 재고 증가와 입고 이력을 한 트랜잭션에 기록한다.', 'SC-01', '재료, 수량, 유통기한, 보관 위치', '갱신된 식재료'),
    ('FIFO·FEFO 출고', '유효(미만료) 로트에서 FIFO 또는 FEFO 순으로 차감한다. 출고량은 유효 재고 이하여야 하고, 같은 요청 키의 재시도는 한 번만 기록하며, 동시 출고에도 재고가 음수가 되지 않는다.', 'SC-01, SC-02', '재료, 수량, 정책, 요청 키', '출고 기록'),
    ('출고 취소', '확정 출고만 한 번 취소할 수 있다. 로트별 배정량 중 아직 유효한 수량은 원래 로트로 복구하고, 만료된 수량은 폐기로 기록한다.', 'SC-04', '출고 ID', '취소된 출고 기록'),
    ('재고 실사', '로트의 확인 수량과 실제 수량·사유를 받는다. 확인 후 재고가 바뀌었으면 409로 거부하고, 로트·총 재고·실사·변동 이력을 한 트랜잭션에 기록한다.', 'SC-03', '로트, 확인 수량, 실제 수량, 사유, 요청 키', '실사 기록'),
    ('유통기한 임박 조회', '오늘부터 3일 이내에 만료되는 잔량 있는 로트를 만료일 순으로 보여 준다. 오늘 만료는 TODAY로 표시한다.', 'SC-01', '조회 시점', '임박 로트 목록'),
    ('재고 변동 조회', '기간·재료·변동 유형으로 이력을 검색하고 최신순/오래된순 정렬과 페이지네이션을 제공한다.', 'SC-04', '기간, 재료, 유형, 정렬, 페이지', '이력 목록과 전체 건수'),
    ('재료별 집계', '조회 기간의 변동을 재료·기록 당시 단위·유형별 건수와 합계로 집계한다. 다른 단위는 합산하지 않는다.', 'SC-04', '기간, 재료, 유형', '재료·단위·유형별 합계'),
    ('단위 변경', '관리자만 단위를 바꾼다. 수량은 환산하지 않고, 단위 버전으로 동시 변경을 거부하며, 과거 이력은 당시 단위를 유지한다.', 'SC-05', '재료, 새 단위, 단위 버전', '갱신된 식재료'),
    ('출고 이력', '최근 출고 100건을 최신순으로 보여 준다.', 'SC-04', '없음', '출고 목록'),
    ('냉장고 현황', '보관 위치 목록과 위치별 사용 가능 로트를 보여 준다.', 'SC-01', '없음', '위치와 로트 목록'),
    ('입고 로트 조회', '재료별 전체 로트와 상태(사용 가능·임박·만료)를 입고순으로 보여 준다.', 'SC-01', '식재료 ID', '로트 목록'),
    ('실사 이력', '최근 실사 100건을 최신순으로 보여 준다.', 'SC-03', '없음', '실사 목록'),
    ('로트 수정', '로트의 유통기한과 보관 위치를 수정한다. 위치는 등록된 위치여야 한다.', 'SC-01', '로트, 유통기한, 위치', '수정된 로트'),
    ('보관 위치 추가', '보관 위치를 등록한다. 이름은 UNIQUE다.', 'SC-01', '위치 이름', '등록된 위치'),
    ('보관 위치 삭제', '관리자만 삭제한다. 잔량이 남은 로트가 있는 위치는 삭제를 거부한다.', 'SC-05', '위치 ID', '삭제 결과'),
    ('재고 현황', '재료별 사용 가능·임박·만료 재고와 부족 기준 이하 여부를 보여 준다.', 'SC-01', '없음', '재료별 재고 요약'),
    ('재고 변동 이력', '재료별 최근 변동 100건을 보여 준다.', 'SC-04', '식재료 ID', '변동 목록'),
    ('보관 로트 조회', '보관 위치별로 잔량 있는 로트와 상태를 보여 준다.', 'SC-01', '없음', '위치별 로트 목록'),
    ('AI 검색과 질문', '질문을 Gemini로 해석하되 결과는 등록된 재료·위치로 검증하고, 수량은 DB 조회 결과만 사용한다. 키가 없으면 일반 검색으로 전환한다.', 'SC-04', '검색어', '해석 결과와 변동 목록'),
    ('사용자 계정과 역할 검사', '계정별 PBKDF2 해시 비밀번호와 역할을 저장하고, 보호 API마다 DB에서 계정 상태와 역할을 다시 확인한다. 관리자 가입은 별도 코드가 필요하다.', 'SC-05', '아이디, 비밀번호, 역할, 관리자 코드', '계정 생성 / 토큰'),
    ('재고 정합성 확인', '재료별 총 재고(stock)와 로트 잔량 합계를 비교해 차이와 불일치 건수를 보여 준다. DB를 변경하지 않는다.', 'SC-06', '인증된 조회 요청', '재료별 차이와 불일치 건수'),
    ('만료 로트 자동 폐기', '유통기한이 지난 로트의 잔량을 0으로 만들고 총 재고 차감과 폐기(DISPOSE) 이력을 남긴다. 재고 조회·출고 전에 별도 트랜잭션으로 실행한다.', 'SC-01, SC-04', '조회 시점', '폐기 처리 결과'),
]
# 함수: (함수 이름들, 관련 요구사항 번호들). report_movements는 두 기능이 공유한다.
functions = [
    (['create_ingredient'], [1]), (['receipt'], [2]), (['create_usage'], [3]), (['cancel_usage'], [4]), (['count_lot'], [5]),
    (['alerts'], [6]), (['report_movements'], [7, 8]), (['change_ingredient_unit'], [9]), (['list_usages'], [10]),
    (['storage'], [11]), (['lots'], [12]), (['adjustment_history'], [13]), (['update_lot'], [14]),
    (['create_storage_location'], [15]), (['delete_storage_location'], [16]), (['ingredients'], [17]), (['movements'], [18]),
    (['storage_lots'], [19]), (['interpret_search'], [20]), (['register_user', 'login_user', 'protect_api'], [21]),
    (['stock_consistency'], [22]), (['dispose_expired'], [23]),
]
SHARED = 'dispose_expired'   # 여러 함수가 호출하는 보조 함수: 질의를 한 번만 적고 함수 ID로 참조한다
INLINE_HELPERS = ('lock_ingredient_with_unit',)

# report_movements의 SQL은 조건에 따라 조합된다. 기본 조건(기간)만 적고 선택 조건은 비고에 적는다.
REPORT_SQL = [
    "SELECT count(*) AS n FROM stock_movements m WHERE m.created_at >= %s AND m.created_at < %s",
    "SELECT m.id,m.created_at,m.ingredient_id,i.name,m.lot_id,m.delta,m.reason,m.unit_snapshot AS unit FROM stock_movements m JOIN ingredients i ON i.id=m.ingredient_id WHERE m.created_at >= %s AND m.created_at < %s ORDER BY m.created_at DESC,m.id DESC LIMIT %s OFFSET %s",
    "SELECT m.ingredient_id,i.name,m.unit_snapshot AS unit,m.reason,count(*) AS count,sum(m.delta) AS amount FROM stock_movements m JOIN ingredients i ON i.id=m.ingredient_id WHERE m.created_at >= %s AND m.created_at < %s GROUP BY m.ingredient_id,i.name,m.unit_snapshot,m.reason ORDER BY i.name,m.unit_snapshot,m.reason",
]
known = ['ingredients', 'inventory_lots', 'storage_locations', 'stock_usages', 'usage_lot_allocations', 'stock_movements', 'stock_adjustments',
         'ingredient_unit_changes', 'pickup_slots', 'reservations', 'reservation_lot_allocations', 'app_users']


def ordered_calls(fn):
    calls = [n for n in ast.walk(nodes[fn]) if isinstance(n, ast.Call)]
    return sorted(calls, key=lambda n: (n.lineno, n.col_offset))


def statements(fn):
    """소스 순서대로 SQL 문을 모은다. 공유 보조 함수 호출은 ('CALL', 이름)으로 남긴다."""
    result = []
    for n in ordered_calls(fn):
        if isinstance(n.func, ast.Attribute) and n.func.attr == 'execute' and n.args and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str):
            sql = ' '.join(n.args[0].value.split())
            if sql not in result:
                result.append(sql)
        elif isinstance(n.func, ast.Name) and n.func.id in INLINE_HELPERS:
            for sql in statements(n.func.id):
                if sql not in result:
                    result.append(sql)
        elif isinstance(n.func, ast.Name) and n.func.id == SHARED and fn != SHARED:
            if ('CALL', SHARED) not in result:
                result.append(('CALL', SHARED))
    return result


def signature(fn):
    node = nodes[fn]
    args = []
    for a in node.args.args:
        args.append(a.arg + (': ' + ast.unparse(a.annotation) if a.annotation else ''))
    route = ''
    for d in node.decorator_list:
        if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr == 'middleware':
            route = '미들웨어 (/api/* 요청마다)  →  '
        elif isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.args and isinstance(d.args[0], ast.Constant):
            route = d.func.attr.upper() + ' ' + d.args[0].value + '  →  '
    prefix = 'async def ' if isinstance(node, ast.AsyncFunctionDef) else 'def '
    return route + prefix + fn + '(' + ', '.join(args) + ')'


def errors(fn, seen=None):
    seen = seen or set()
    seen.add(fn)
    codes = set()
    node = nodes[fn]
    for n in ast.walk(node):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name):
            if n.func.id == 'HTTPException' and n.args and isinstance(n.args[0], ast.Constant):
                codes.add(n.args[0].value)
            elif n.func.id in nodes and n.func.id not in seen and n.func.id != SHARED:
                codes |= errors(n.func.id, seen)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == 'JSONResponse':
            for k in n.keywords:
                if k.arg == 'status_code' and isinstance(k.value, ast.Constant):
                    codes.add(k.value.value)
    if any(isinstance(a.annotation, ast.Name) and a.annotation.id in classes for a in node.args.args) or fn == 'report_movements':
        codes.add(422)
    return codes


def success(fn):
    for d in nodes[fn].decorator_list:
        if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr == 'middleware':
            return '요청 통과 (실패 시 401/403)'
        if isinstance(d, ast.Call):
            for k in d.keywords:
                if k.arg == 'status_code':
                    return f'{k.value.value} 생성'
            if isinstance(d.func, ast.Attribute):
                return '200 조회' if d.func.attr == 'get' else '200 처리'
    return '반환값 없음 (내부 함수)' if fn == SHARED else '요청 통과 또는 401/403'


def writes(fn):
    sqls = REPORT_SQL if fn == 'report_movements' else [x for x in statements(fn) if isinstance(x, str)]
    return any(x.split()[0] in ('INSERT', 'UPDATE', 'DELETE') or 'FOR UPDATE' in x for x in sqls)


def lock_note(sql, fn):
    if 'pg_advisory_xact_lock' in sql:
        return '트랜잭션 범위 advisory lock (같은 요청 키 직렬화)'
    if 'FOR UPDATE' in sql:
        return 'FOR UPDATE 행 잠금 (커밋/롤백 시 해제)'
    if 'FOR KEY SHARE' in sql:
        return 'FOR KEY SHARE (위치 삭제와 충돌 방지)'
    if sql.split()[0] in ('INSERT', 'UPDATE', 'DELETE'):
        return '같은 트랜잭션 (with connect(): 예외 시 전체 ROLLBACK)'
    if writes(fn):
        return '같은 트랜잭션 안의 읽기 (READ COMMITTED)'
    return '읽기 전용 (READ COMMITTED)'


def index_note(sql):
    s = sql
    if 'pg_advisory_xact_lock' in s:
        return '해당 없음 (잠금 함수)'
    if s.startswith('INSERT'):
        return 'INSERT: PK·UNIQUE·FK·CHECK 제약 검사'
    if 'WHERE m.created_at >= %s' in s and 'LIMIT %s OFFSET' in s:
        return f'idx_movements_created_id (created_at DESC, id DESC). {MEASURE}: 인덱스 없음 Seq Scan+Sort 4.813ms·버퍼 310 → Index Scan 0.068ms·버퍼 3 (sql/bench_explain.sql)'
    if 'count(*) AS n FROM stock_movements' in s:
        return f'idx_movements_created_id. {MEASURE}: Bitmap Index Scan 0.147ms'
    if 'GROUP BY m.ingredient_id' in s:
        return f'idx_movements_created_id + Hash Join + HashAggregate. {MEASURE}: 0.710ms'
    if 'FROM stock_movements m JOIN ingredients i' in s and 'cardinality' in s:
        return 'idx_movements_created_id (기간 조건) — 설계 근거'
    if 'id IN (SELECT ingredient_id FROM inventory_lots' in s:
        return f'idx_inventory_lots_fifo로 재료별 만료 로트 존재 확인 (Nested Loop Semi Join). {MEASURE}: 4.725ms'
    if re.search(r'FROM inventory_lots WHERE ingredient_id=%s AND remaining>0', s):
        return f'idx_inventory_lots_fifo (ingredient_id, received_at, id) WHERE remaining>0. {MEASURE}: Bitmap Index Scan, 0.329ms'
    if 'FROM inventory_lots WHERE ingredient_id=%s ORDER BY received_at' in s:
        return f'부분 인덱스 범위 밖(remaining=0 로트 포함) → Seq Scan. {MEASURE}: 2.073ms. 개선 후보: (ingredient_id, received_at) 일반 인덱스'
    if "BETWEEN (now() AT TIME ZONE 'Asia/Seoul')::date" in s and 'FROM inventory_lots l JOIN' in s:
        return f'idx_inventory_lots_expiry (expires_on) WHERE remaining>0. {MEASURE}: Bitmap Index Scan, 0.991ms'
    if 'FROM inventory_lots l JOIN ingredients i' in s:
        return 'remaining>0 조건의 부분 인덱스 후보, 전체 위치 목록이라 Seq Scan 예상 — 설계 근거'
    if 'LEFT JOIN inventory_lots l' in s and 'difference' in s:
        return f'전체 재료 GROUP BY 집계 → Seq Scan + Hash Join (의도된 전체 검사). {MEASURE}: 14.665ms'
    if 'LEFT JOIN inventory_lots l' in s:
        return '전체 재료 GROUP BY 집계 → Seq Scan + Hash Join 예상 — 설계 근거'
    if 'FROM stock_usages u JOIN ingredients i' in s:
        return f'idx_stock_usages_created + ingredients_pkey. {MEASURE}: Index Scan, 0.278ms'
    if 'FROM stock_movements WHERE ingredient_id=%s' in s:
        return f'idx_movements_ingredient_created (ingredient_id, created_at DESC) + id 정렬. {MEASURE}: Bitmap Index Scan, 0.401ms'
    if 'request_key=%s' in s:
        t = 'stock_usages' if 'stock_usages' in s else 'stock_adjustments'
        extra = f' {MEASURE}: Index Scan, 0.170ms' if t == 'stock_usages' else ' — 설계 근거'
        return f'UNIQUE 인덱스 {t}_request_key_key.' + extra
    if 'FROM app_users WHERE username' in s:
        return 'UNIQUE 인덱스 app_users_username_key (행이 적으면 Seq Scan 선택)'
    if 'FROM storage_locations WHERE name' in s:
        return 'UNIQUE 인덱스 storage_locations_name_key'
    if 'FROM inventory_lots WHERE location' in s:
        return f'location 인덱스 없음 → Seq Scan, LIMIT 1로 조기 종료. {MEASURE}: 0.030ms'
    if 'usage_lot_allocations a JOIN stock_usages u ON u.id=a.usage_id WHERE a.lot_id' in s:
        return 'PK(usage_id, lot_id)의 선두 열이 아니라 lot_id 조건은 Seq Scan 예상 — 설계 근거'
    if re.search(r'WHERE a\.(usage_id|reservation_id)=%s', s):
        return 'PK(usage_id/reservation_id, lot_id) 선두 열 조건 + inventory_lots_pkey'
    if re.search(r'WHERE (\w+\.)?id=%s', s):
        table = next((t for t in known if re.search(r'\b(FROM|UPDATE|INTO)\s+' + t + r'\b', s)), '')
        note = f' {MEASURE}: Index Scan, 0.127ms' if table == 'inventory_lots' and 'FOR UPDATE' in s else ''
        return f'PK 인덱스 {table}_pkey.' + note if table else 'PK 인덱스'
    if 'ORDER BY id' in s or 'ORDER BY a.created_at' in s:
        return '소규모 목록 조회 → Seq Scan/정렬 허용 — 설계 근거'
    if 'reservation_lot_allocations a JOIN reservations r' in s:
        return '호환용 예약 기능. lot_id 단독 조건이라 Seq Scan 예상 — 설계 근거'
    return '설계 근거: 소규모 테이블'


headers = {
    'Requirement': ['요구사항 ID', '구분', '요구사항명', '상세 설명 (업무 규칙)', '우선순위', '관련 시나리오', '비고'],
    'Feature': ['기능 ID', '기능명', '상세 설명', '구분', '관련 요구사항 ID', '입력', '출력', '담당자', '비고'],
    'Function': ['함수 ID', '함수명', '함수 원형 (signature)', '설명', '관련 기능 ID', '사용 질의 ID', '반환값 · 오류 처리', '소스 파일', '비고'],
    'Query': ['질의 ID', '질의명', '유형', 'SQL 문', '관련 함수 ID', '사용 테이블', '트랜잭션 · 잠금', '인덱스 · 성능', '비고'],
    'Test': ['테스트 ID', '관련 요구사항 ID', '테스트 상황', '실행 방법 (명령·절차)', '기대 결과', '실제 결과', '통과 여부', '비고'],
    'DataDictionary': ['테이블', '컬럼', '의미', '자료형', '키', 'NULL 허용', '기본값', '제약조건 (CHECK 등)', '비고']}
widths = {'Requirement': [12, 8, 20, 60, 9, 14, 30], 'Feature': [12, 20, 40, 8, 14, 28, 22, 10, 20],
          'Function': [12, 26, 48, 30, 14, 30, 30, 22, 36], 'Query': [12, 22, 9, 90, 12, 26, 28, 48, 26],
          'Test': [12, 18, 22, 44, 40, 40, 9, 26], 'DataDictionary': [26, 18, 44, 16, 30, 10, 16, 40, 34]}

# ---- 데이터 사전: sql/schema.sql의 최종 상태(ALTER 반영)를 파싱한다 ----
TABLE_DESC = {
    'ingredients': '식재료 기준 정보와 총 재고',
    'storage_locations': '입고 시 선택하는 보관 위치 목록',
    'inventory_lots': '입고 단위(로트)별 잔량과 유통기한',
    'stock_adjustments': '재고 실사로 로트 잔량을 조정한 기록',
    'stock_usages': '출고(사용) 요청 기록',
    'usage_lot_allocations': '출고가 각 로트에서 차감한 양 (출고–로트 다대다 해소)',
    'stock_movements': '모든 재고 변동의 원장 (입고·폐기·출고·취소·조정)',
    'pickup_slots': '픽업 시간대 (호환용: 예약 화면은 제거, 테이블·API 유지)',
    'reservations': '픽업 예약 (호환용)',
    'reservation_lot_allocations': '예약이 각 로트에서 확보한 양 (호환용)',
    'ingredient_unit_changes': '재료 단위 변경 이력',
    'app_users': '로그인 계정과 역할',
}
COL_DESC = {
    'id': '대리 기본키 (자동 증가)',
    ('ingredients', 'name'): '재료 이름', ('ingredients', 'unit'): '수량 단위 (g, ml, 개 등)',
    ('ingredients', 'stock'): '총 재고 = 유효 로트 잔량 합계 (의도적 파생 속성)', ('ingredients', 'threshold'): '재고 부족 판정 기준량',
    ('ingredients', 'archived_at'): '삭제(보관 처리) 시각; NULL이면 사용 중', ('ingredients', 'unit_revision'): '단위 변경 버전 (동시 변경 감지용 낙관적 잠금)',
    ('storage_locations', 'name'): '보관 위치 이름',
    ('inventory_lots', 'ingredient_id'): '로트의 재료', ('inventory_lots', 'received_at'): '입고 시각 (FIFO 순서 기준)',
    ('inventory_lots', 'expires_on'): '유통기한 (FEFO 순서 기준); NULL이면 기한 없음', ('inventory_lots', 'location'): '보관 위치 이름 (storage_locations.name 값)',
    ('inventory_lots', 'initial_amount'): '입고 수량', ('inventory_lots', 'remaining'): '현재 잔량',
    ('stock_adjustments', 'ingredient_id'): '조정한 재료', ('stock_adjustments', 'lot_id'): '조정한 로트',
    ('stock_adjustments', 'before_amount'): '실사 전 로트 잔량', ('stock_adjustments', 'after_amount'): '실사로 확인한 잔량',
    ('stock_adjustments', 'reason'): '조정 사유', 'request_key': '요청 키 (재시도 시 중복 처리 방지)', 'request_hash': '요청 내용 해시 (같은 키의 다른 내용 감지)',
    'created_at': '기록 시각', 'unit_snapshot': '기록 당시 단위 (트리거 capture_history_unit가 채움)', 'note': '메모',
    'status': '상태 (CONFIRMED 확정 / CANCELLED 취소)', 'cancelled_at': '취소 시각; 확정 상태면 NULL', 'policy': '로트 차감 순서 (FIFO 입고순 / FEFO 유통기한순)',
    ('stock_usages', 'ingredient_id'): '출고한 재료', ('stock_usages', 'amount'): '출고 수량',
    ('usage_lot_allocations', 'usage_id'): '출고', ('usage_lot_allocations', 'lot_id'): '차감한 로트', ('usage_lot_allocations', 'amount'): '이 로트에서 차감한 양',
    ('stock_movements', 'ingredient_id'): '변동된 재료', ('stock_movements', 'lot_id'): '변동된 로트 (해당 시)', ('stock_movements', 'usage_id'): '관련 출고 (출고·취소 시)',
    ('stock_movements', 'reservation_id'): '관련 예약 (예약·취소 시)', ('stock_movements', 'delta'): '재고 변화량 (+ 증가 / - 감소)',
    ('stock_movements', 'reason'): '변동 유형',
    ('pickup_slots', 'starts_at'): '픽업 시작 시각', ('pickup_slots', 'ends_at'): '픽업 종료 시각', ('pickup_slots', 'capacity'): '최대 예약 수', ('pickup_slots', 'reserved'): '확정된 예약 수',
    ('reservations', 'slot_id'): '픽업 시간대', ('reservations', 'ingredient_id'): '예약한 재료', ('reservations', 'amount'): '예약 수량',
    ('reservation_lot_allocations', 'reservation_id'): '예약', ('reservation_lot_allocations', 'lot_id'): '확보한 로트', ('reservation_lot_allocations', 'amount'): '이 로트에서 확보한 양',
    ('ingredient_unit_changes', 'ingredient_id'): '단위를 바꾼 재료', ('ingredient_unit_changes', 'old_unit'): '변경 전 단위', ('ingredient_unit_changes', 'new_unit'): '변경 후 단위',
    ('ingredient_unit_changes', 'old_stock'): '변경 시점 재고 (변경 전)', ('ingredient_unit_changes', 'new_stock'): '변경 시점 재고 (수량 환산 없음)',
    ('ingredient_unit_changes', 'changed_at'): '변경 시각',
    ('app_users', 'username'): '로그인 아이디', ('app_users', 'password_hash'): 'PBKDF2-SHA256 비밀번호 해시', ('app_users', 'role'): '역할 (admin 관리자 / staff 재고 담당자)',
    ('app_users', 'active'): '계정 사용 여부',
}
COL_NOTE = {
    ('ingredients', 'stock'): '로트를 바꾸는 트랜잭션이 재료 행을 잠그고 함께 갱신; 정합성 검사로 대조',
    ('inventory_lots', 'location'): 'FK 아님: 응용 프로그램이 등록 위치인지 검증, 잔량 있는 위치는 삭제 거부',
    ('stock_movements', 'reason'): '스키마 후반에서 CHECK를 교체해 RESERVE·RESERVE_CANCEL·ADJUSTMENT 추가',
}
KEYWORDS = ('NOT', 'NULL', 'PRIMARY', 'REFERENCES', 'UNIQUE', 'CHECK', 'DEFAULT', 'GENERATED')


def split_top(body):
    parts, depth, cur = [], 0, ''
    for ch in body:
        depth += (ch == '(') - (ch == ')')
        if ch == ',' and depth == 0:
            parts.append(cur.strip()); cur = ''
        else:
            cur += ch
    return parts + ([cur.strip()] if cur.strip() else [])


def checks_in(text):
    out, i = [], 0
    while (i := text.upper().find('CHECK', i)) >= 0:
        j = text.index('(', i); depth = 0
        for k in range(j, len(text)):
            depth += (text[k] == '(') - (text[k] == ')')
            if depth == 0:
                out.append(text[j + 1:k]); i = k; break
    return out


def parse_column(table, d):
    words = d.split()
    name, typ = words[0], []
    for w in words[1:]:
        if w.upper().startswith(KEYWORDS):
            break
        typ.append(w)
    up = d.upper()
    keys = []
    if 'PRIMARY KEY' in up:
        keys.append('PK')
    if m := re.search(r'REFERENCES\s+(\w+)\((\w+)\)', d):
        keys.append(f'FK → {m[1]}.{m[2]}')
    if re.search(r'\bUNIQUE\b', up):
        keys.append('UNIQUE')
    default = 'IDENTITY (자동 증가)' if 'IDENTITY' in up else (m[1] if (m := re.search(r"DEFAULT\s+('[^']*'|\S+)", d)) else '')
    return {'table': table, 'col': name, 'type': ' '.join(typ), 'keys': keys, 'null': not ('NOT NULL' in up or 'PRIMARY KEY' in up),
            'default': default, 'checks': checks_in(d)}


def data_dictionary():
    sql = (root / 'sql/schema.sql').read_text(encoding='utf-8')
    sql = re.sub(r'\$\$.*?\$\$', '', sql, flags=re.S)
    tables, extra = {}, {}
    for stmt in (s.strip() for s in sql.split(';')):
        flat = ' '.join(stmt.split())
        if m := re.match(r'CREATE TABLE (?:IF NOT EXISTS )?(\w+) \((.*)\)$', flat):
            t = m[1]; tables[t] = []; extra[t] = []
            for part in split_top(m[2]):
                if part.upper().startswith('PRIMARY KEY'):
                    cols = re.findall(r'\w+', part[part.index('(') + 1:])
                    for c in tables[t]:
                        if c['col'] in cols:
                            c['keys'].insert(0, 'PK(복합)'); c['null'] = False
                elif part.upper().startswith('CHECK'):
                    extra[t].extend(checks_in(part))
                else:
                    tables[t].append(parse_column(t, part))
        elif m := re.match(r'ALTER TABLE (\w+) ADD COLUMN (.*)$', flat):
            tables[m[1]].append(parse_column(m[1], m[2]))
        elif m := re.match(r'ALTER TABLE (\w+) ALTER COLUMN (\w+) SET NOT NULL$', flat):
            next(c for c in tables[m[1]] if c['col'] == m[2])['null'] = False
        elif m := re.match(r'ALTER TABLE (\w+) ADD CONSTRAINT \w+ CHECK\((\w+) (.*)\)$', flat):
            c = next(c for c in tables[m[1]] if c['col'] == m[2])
            c['checks'] = [f'{m[2]} {m[3]}']
    rows = []
    for t, cols in tables.items():
        rows.append([t, '(테이블)', TABLE_DESC[t], '', '', '', '', '; '.join(extra[t]), ''])
        for c in cols:
            desc = COL_DESC.get((t, c['col'])) or COL_DESC.get(c['col'], '')
            assert desc, f'설명 없음: {t}.{c["col"]}'
            rows.append([t, c['col'], desc, c['type'], ', '.join(c['keys']), 'Y' if c['null'] else 'N', c['default'], '; '.join(c['checks']), COL_NOTE.get((t, c['col']), '')])
    return rows
wb = Workbook(); wb.remove(wb.active)
for name, header in headers.items():
    s = wb.create_sheet(name); s.append([name + ' 명세']); s.append(header); s.append([]); s.freeze_panes = 'B4'
    s['A1'].font = Font(bold=True, size=13)
    s.row_dimensions[2].height = 28
    for cell in s[2]:
        cell.font = Font(bold=True, color='FFFFFF'); cell.fill = PatternFill('solid', fgColor='235840'); cell.alignment = Alignment(wrap_text=True, vertical='center')
    for i, w in enumerate(widths[name], 1):
        s.column_dimensions[get_column_letter(i)].width = w

for num, (label, desc, scenario, inputs, output) in enumerate(requirements, 1):
    wb['Requirement'].append([f'REQ-{num:02}', '기능', label, desc, '필수', scenario, ''])
    wb['Feature'].append([f'FEAT-{num:02}', label, desc, '핵심', f'REQ-{num:02}', inputs, output, OWNER, ''])

func_id = {}
for i, (fns, _) in enumerate(functions, 1):
    for fn in fns:
        func_id[fn] = f'FUNC-{i:02}'

qnumber = 0
query_rows = []
for i, (fns, reqs) in enumerate(functions, 1):
    fid = f'FUNC-{i:02}'
    ids, notes = [], []
    for fn in fns:
        stmts = REPORT_SQL if fn == 'report_movements' else statements(fn)
        for sql in stmts:
            if isinstance(sql, tuple):
                notes.append(f'먼저 {func_id[SHARED]}(dispose_expired)를 별도 트랜잭션으로 호출')
                continue
            qnumber += 1; qid = f'QRY-{qnumber:03}'; ids.append(qid)
            tables = ', '.join(t for t in known if re.search(r'\b' + t + r'\b', sql)) or '없음'
            remark = '재료·유형 조건은 선택 시 AND로 추가, 정렬 방향은 선택값 (모두 매개변수 바인딩)' if fn == 'report_movements' else ('여러 함수가 공유 (FUNC 참조)' if fn == SHARED else '')
            query_rows.append([qid, fn, sql.split()[0], sql, fid, tables, lock_note(sql, fn), index_note(sql), remark])
    feats = ', '.join(f'FEAT-{r:02}' for r in reqs)
    desc = ' / '.join(requirements[r - 1][0] for r in reqs)
    codes = sorted(set().union(*(errors(fn) for fn in fns)))
    ret = ' / '.join(success(fn) for fn in fns) + ('; 오류 ' + ', '.join(str(c) for c in codes) if codes else '')
    if fns == ['report_movements']:
        notes.append('두 기능(변동 조회, 재료별 집계)이 같은 API 응답의 items/summary를 사용')
    if fns[0] == SHARED:
        notes.append('호출: alerts, create_usage, lots, ingredients, storage_lots')
    wb['Function'].append([fid, ' / '.join(fns), '\n'.join(signature(fn) for fn in fns), desc, feats, ', '.join(ids) if ids else '없음', ret, 'backend/fresh_main.py', '; '.join(notes)])
for row in query_rows:
    wb['Query'].append(row)

run = 'backend 폴더, TEST_DATABASE_URL=격리 DB: python -m pytest tests/test_fresh.py::'
tests = [
    ('REQ-03', '동시 출고', 'test_concurrent_and_cancel', '유효 재고 200g에 150g 출고 2건 동시 요청 → 성공 1건, 부족 1건; 취소 후 200g', '201 1건, 409 1건; 취소 후 200g, 두 번째 취소 409'),
    ('REQ-03', '재시도와 오류 롤백', 'test_retry_and_error_rollback', '같은 요청 키 재시도는 1건만 기록, 다른 내용은 409; 이력 INSERT 오류 시 재고 유지', '재시도 같은 ID, 다른 내용 409, 강제 오류 후 190g 유지'),
    ('REQ-03', 'FIFO·FEFO', 'test_fifo_fefo', 'FIFO는 먼저 입고한 로트, FEFO는 먼저 만료되는 로트에서 차감', '정책별로 기대한 로트에 배정됨'),
    ('REQ-05', '실사 오류 롤백', 'test_count_rolls_back_if_movement_fails', '조정 이력 INSERT 오류 시 로트·총 재고·실사 기록 모두 롤백', '로트 100g, 총 200g, 조정 0건'),
    ('REQ-07', '검색과 집계', 'test_reports_filter_pagination_and_unit_separation', '기간·재료·유형 필터 2건, 페이지 분리, 합계 -30g, 잘못된 기간 422', '2건, 페이지별 1건, 합계 -30g, 422'),
    ('REQ-09', '단위 변경', 'test_unit_change_keeps_numbers_and_preserves_history_units', '수량 환산 없이 단위 변경, 과거 이력은 g 유지', '재고 170 유지, 단위 개, 과거 이력 g'),
    ('REQ-21', '가입·로그인·서버 권한 검사', 'test_account_login_and_server_role_checks', '미로그인 401, 잘못된 관리자 코드 403, 중복 아이디 409, 담당자의 관리자 API 403, 비밀번호 해시 저장', '모든 응답 코드 일치, 저장값 pbkdf2_sha256$… 형식'),
    ('REQ-22', '재고 불일치 감지', 'test_stock_consistency_detects_mismatch_without_modifying_stock', '불일치 1건과 차이 표시, DB 변경 없음', '불일치 1건 표시, 재고 값 변경 없음'),
    ('REQ-01, REQ-02, REQ-03', '잘못된 입력 (API)', 'test_invalid_api_inputs_are_rejected_without_changes', '음수 수량·지난 유통기한·없는 위치 422, 없는 재료 404, 중복 이름 409, 빈 이름 422, 0 출고 422, 재고 초과 409; DB 변경 없음', '모든 응답 코드 일치; 재고 200g, 로트 2개, 출고 0건, 변동 이력 0건 유지'),
    ('REQ-02, REQ-03', '무결성 제약 위반 (DB)', 'test_db_constraints_reject_invalid_rows', 'SQL 직접 실행 시 CHECK(음수 수량, 잔량>입고량, 음수 재고, 정책 LIFO)·FK(없는 재료)·UNIQUE(중복 이름) 위반 예외', 'CheckViolation 4건, ForeignKeyViolation 1건, UniqueViolation 1건; 데이터 변경 없음'),
    ('REQ-05', '동시 실사', 'test_simultaneous_counts_only_one_succeeds', '같은 로트에 같은 확인 수량으로 실사 2건 동시 제출 → 1건만 성공', '201 1건, 409 1건'),
]
for n, (req, name, method, expected, actual) in enumerate(tests, 1):
    wb['Test'].append([f'TEST-{n:02}', req, name, run + method, expected, actual, '통과', f'{TEST_DATE} 격리 테스트 DB(fresh_test)'])
wb['Test'].append([f'TEST-{len(tests) + 1:02}', 'REQ-07', '인덱스 성능 (실행 계획)', 'docker compose cp sql/bench_explain.sql db:/tmp/bench_explain.sql; docker compose exec db psql -U freshstock -d freshstock -P pager=off -f /tmp/bench_explain.sql',
                   '변동 이력 3만 건에서 기간·최신순 20건 조회가 인덱스 사용 시 Index Scan으로 바뀌고 읽는 버퍼가 줄어듦',
                   '인덱스 없음: Seq Scan+Sort 5.644ms, 버퍼 310 → 인덱스: Index Scan 0.107ms, 버퍼 3', '통과', f'{TEST_DATE} 로컬 Docker PostgreSQL 16 (2026-12-16 측정도 버퍼 310 → 3)'])
# Docker로 실행한 응용에서 직접 확인한 시연 상황
live = [
    ('REQ-02, REQ-03, REQ-22', '정상 실행과 결과 검증', 'README의 시연 1: 상추 300g 입고 → FEFO 200g 출고 → 정합성 검사', '상추 재고가 1500g → 1800g → 1600g으로 바뀌고 불일치 0건', '1500g → 1800g → 1600g, 불일치 0건'),
    ('REQ-03', '실행 중 중단과 롤백', 'python scripts/demo_rollback.py --user demo_staff', '세션을 강제 종료하면 미커밋 1000g 차감은 롤백되고, 대기하던 500g 출고만 반영', '세션 종료(FATAL) 후 출고 201, 양파 1800g → 1300g, 불일치 0건'),
    ('공통', '빈 DB 재현', 'docker compose up --build (빈 볼륨: sql/schema.sql → sql/seed.sql 자동 실행)', '오류 없이 테이블이 만들어지고 초기 데이터가 입력됨', '재료 8종, 로트 12개, 출고 7건, 변동 이력 21건, 실사 1건 입력'),
]
for req, name, how, expected, actual in live:
    wb['Test'].append([f"TEST-{wb['Test'].max_row - 2:02}", req, name, how, expected, actual, '통과', f'{TEST_DATE} 로컬 Docker PostgreSQL 16'])

dd_rows = data_dictionary()
dd = wb['DataDictionary']
dd['A1'] = '데이터 사전 (sql/schema.sql 최종 상태 기준; NULL 허용 Y/N)'
for row in dd_rows:
    dd.append(row)
    if row[1] == '(테이블)':
        for cell in dd[dd.max_row]:
            cell.font = Font(bold=True); cell.fill = PatternFill('solid', fgColor='E3EFE7')

for s in wb:
    for row in s.iter_rows(min_row=4):
        longest = max(((len(str(cell.value or '')) + 2 * str(cell.value or '').count('\n')) / max(8, (s.column_dimensions[cell.column_letter].width or 24) * 0.9) for cell in row), default=1)
        s.row_dimensions[row[0].row].height = min(400, max(30, 15 * (int(longest) + 1)))
        for cell in row:
            cell.alignment = Alignment(vertical='top', wrap_text=True)
wb.save(out)
print('saved', out, len(functions), 'functions', qnumber, 'queries', len(tests) + 1 + len(live), 'tests')
