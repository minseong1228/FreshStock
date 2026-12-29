"""FreshStock 명세서(xlsx) 생성 스크립트.

사용법: python docs/make_spec.py [출력 경로]
기본 출력: docs/FreshStock_spec.xlsx
backend/fresh_main.py를 읽어 함수 원형과 SQL 문을 소스 순서대로 추출하고,
sql/schema.sql을 읽어 데이터 사전을 만든다.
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
TEST_DATE = '2026-12-29'
TEST_ENV = '로컬 PostgreSQL 16.2 (pgserver 내장 빌드)'
BENCH = '측정(2026-12-29, PostgreSQL 16.2, 시험 로트 3만·변동 이력 3만, sql/bench_explain.sql)'

# 요구사항: (이름, 상세 설명(업무 규칙), 관련 시나리오, 기능 입력, 기능 출력)
requirements = [
    ('식재료 등록', '이름·단위·부족 기준을 로그인한 계정의 재료로 등록한다. 이름은 계정 안에서 UNIQUE(owner_id, name)이며 같은 이름은 409, 공백 이름은 422로 거부한다.', 'SC-01', '이름, 단위, 부족 기준', '등록된 식재료'),
    ('입고 처리', '양수 수량, 오늘 이후 유통기한, 자기 계정에 등록된 보관 위치(FK)로 로트를 만들고 총 재고 증가와 입고 이력을 한 트랜잭션에 기록한다. 요청 키(Idempotency-Key)가 필수이며 같은 키의 재시도는 한 번만 저장한다. 입고자를 기록한다.', 'SC-01', '재료, 수량, 유통기한, 보관 위치, 요청 키', '갱신된 식재료, 로트 ID, 재전송 여부'),
    ('FIFO·FEFO 출고', '유효(미만료) 로트에서 FIFO 또는 FEFO 순으로 차감한다. 출고량은 유효 재고 이하여야 하고, 같은 요청 키의 재시도는 한 번만 기록하며, 동시 출고에도 재고가 음수가 되지 않는다. 출고자를 기록한다.', 'SC-01, SC-02', '재료, 수량, 정책, 요청 키', '출고 기록'),
    ('출고 취소', '확정 출고만 한 번 취소할 수 있다. 로트별 배정량 중 아직 유효한 수량은 원래 로트로 복구하고, 만료된 수량은 폐기로 기록한다. 취소자를 기록한다.', 'SC-04', '출고 ID', '취소된 출고 기록'),
    ('재고 실사', '로트의 확인 수량과 실제 수량·사유를 받는다. 확인 후 재고가 바뀌었으면 409로 거부하고, 로트·총 재고·실사·변동 이력을 한 트랜잭션에 기록한다. 실사자를 기록한다.', 'SC-03', '로트, 확인 수량, 실제 수량, 사유, 요청 키', '실사 기록'),
    ('유통기한 임박 조회', '오늘부터 3일 이내에 만료되는 잔량 있는 로트를 만료일 순으로 보여 준다. 오늘 만료는 TODAY로 표시한다.', 'SC-01', '조회 시점', '임박 로트 목록'),
    ('재고 변동 조회', '기간·재료·변동 유형으로 이력을 검색하고 최신순/오래된순 정렬과 페이지네이션을 제공한다. 각 변동의 처리자를 함께 보여 준다.', 'SC-04', '기간, 재료, 유형, 정렬, 페이지', '이력 목록과 전체 건수'),
    ('재료별 집계', '조회 기간의 변동을 재료·기록 당시 단위·유형별 건수와 합계로 집계한다. 다른 단위는 합산하지 않는다.', 'SC-04', '기간, 재료, 유형', '재료·단위·유형별 합계'),
    ('단위 변경', '관리자만 단위를 바꾼다. 수량은 환산하지 않고, 단위 버전으로 동시 변경을 거부하며, 과거 이력은 당시 단위를 유지한다. 변경자를 기록한다.', 'SC-05', '재료, 새 단위, 단위 버전', '갱신된 식재료'),
    ('출고 이력', '최근 출고 100건을 최신순으로 출고자·취소자와 함께 보여 준다.', 'SC-04', '없음', '출고 목록'),
    ('냉장고 현황', '자기 계정의 보관 위치 목록과 위치별 사용 가능 로트를 보여 준다.', 'SC-01', '없음', '위치와 로트 목록'),
    ('입고 로트 조회', '재료별 전체 로트와 상태(사용 가능·임박·만료), 보관 위치, 입고자를 입고순으로 보여 준다.', 'SC-01', '식재료 ID', '로트 목록'),
    ('실사 이력', '최근 실사 100건을 최신순으로 실사자와 함께 보여 준다.', 'SC-03', '없음', '실사 목록'),
    ('로트 수정', '로트의 유통기한과 보관 위치를 수정한다. 위치는 자기 계정에 등록된 위치여야 한다.', 'SC-01', '로트, 유통기한, 위치', '수정된 로트'),
    ('보관 위치 추가', '보관 위치를 계정별로 등록한다. 이름은 계정 안에서 UNIQUE다.', 'SC-01', '위치 이름', '등록된 위치'),
    ('보관 위치 삭제', '관리자만 삭제한다. 잔량이 남은 로트나 입고 이력(FK)이 있는 위치는 삭제를 거부한다.', 'SC-05', '위치 ID', '삭제 결과'),
    ('재고 현황', '재료별 사용 가능·임박·만료 재고와 부족 기준 이하 여부를 보여 준다.', 'SC-01', '없음', '재료별 재고 요약'),
    ('재고 변동 이력', '재료별 최근 변동 100건을 처리자와 함께 보여 준다.', 'SC-04', '식재료 ID', '변동 목록'),
    ('보관 로트 조회', '보관 위치별로 잔량 있는 로트와 상태를 보여 준다.', 'SC-01', '없음', '위치별 로트 목록'),
    ('AI 검색과 질문', '질문을 Gemini로 해석하되 결과는 자기 계정의 재료·위치로 검증하고, 수량은 DB 조회 결과만 사용한다. 키가 없으면 일반 검색으로 전환한다.', 'SC-04', '검색어', '해석 결과와 변동 목록'),
    ('사용자 계정과 역할 검사', '계정별 PBKDF2 해시 비밀번호와 역할을 저장하고, 보호 API마다 DB에서 계정 상태와 역할을 다시 확인한다. 관리자 가입은 별도 코드가 필요하다. 새 계정은 빈 재고와 기본 보관 위치 4곳으로 시작한다.', 'SC-05', '아이디, 비밀번호, 역할, 관리자 코드', '계정 생성 / 토큰'),
    ('재고 정합성 확인', '재료별 총 재고(stock)와 로트 잔량 합계를 비교해 차이와 불일치 건수를 보여 준다. 불일치 저장 자체는 DB 지연 제약 트리거가 COMMIT 시 거부한다.', 'SC-06', '인증된 조회 요청', '재료별 차이와 불일치 건수'),
    ('만료 로트 자동 폐기', '유통기한이 지난 로트의 잔량을 0으로 만들고 총 재고 차감과 폐기(DISPOSE) 이력을 남긴다. 서버 자동 처리이므로 처리자는 NULL이다. 재고 조회·출고 전에 해당 계정 재고만 별도 트랜잭션으로 정리한다.', 'SC-01, SC-04', '조회 시점, 계정', '폐기 처리 결과'),
    ('식재료 삭제와 복구', '관리자만 재료를 보관 처리(archived_at)하고 복구한다. 재고와 이력은 지우지 않으며, 보관된 재료에는 입고·출고할 수 없다.', 'SC-05', '식재료 ID', '보관/복구된 식재료'),
    ('사용자별 재고 분리', '재료·보관 위치·로트는 owner_id로 계정에 속한다. 모든 조회·변경은 로그인한 계정의 데이터로 제한하고, 로트는 복합 FK로 같은 계정의 재료와 보관 위치만 참조한다. 다른 계정의 재료 ID로 요청하면 404다.', 'SC-07', '로그인 토큰', '해당 계정의 데이터만'),
    ('재료 소진·폐기 분석 (CTE)', '기간(1~365일) 동안의 입고·사용·폐기량을 CTE로 모아 일평균 사용량, 남은 일수, 폐기율을 계산한다. 남은 일수가 짧은 재료부터 보여 준다.', 'SC-04', '기간 일수', '재료별 분석 결과'),
]
# 함수: (함수 이름들, 관련 요구사항 번호들). report_movements는 두 기능이 공유한다.
functions = [
    (['create_ingredient'], [1]), (['receipt'], [2]), (['create_usage'], [3]), (['cancel_usage'], [4]), (['count_lot'], [5]),
    (['alerts'], [6]), (['report_movements'], [7, 8]), (['change_ingredient_unit'], [9]), (['list_usages'], [10]),
    (['storage'], [11]), (['lots'], [12]), (['adjustment_history'], [13]), (['update_lot'], [14]),
    (['create_storage_location'], [15]), (['delete_storage_location'], [16]), (['ingredients'], [17]), (['movements'], [18]),
    (['storage_lots'], [19]), (['interpret_search'], [20]), (['register_user', 'login_user', 'current_user', 'protect_api'], [21]),
    (['stock_consistency'], [22]), (['dispose_expired'], [23]), (['archive_ingredient', 'archived_ingredients', 'restore_ingredient'], [24]),
    (['me'], [25]), (['ingredient_analysis'], [26]),
]
SHARED = 'dispose_expired'   # 여러 함수가 호출하는 보조 함수: 질의를 한 번만 적고 함수 ID로 참조한다
INLINE_HELPERS = ('lock_ingredient_with_unit', 'find_location', 'lock_request_key', 'create_account')

# report_movements의 SQL은 조건에 따라 조합된다. 기본 조건(계정·기간)만 적고 선택 조건은 비고에 적는다.
WHERE = 'i.owner_id = %s AND m.created_at >= %s AND m.created_at < %s'
REPORT_SQL = [
    f"SELECT count(*) AS n FROM stock_movements m JOIN ingredients i ON i.id=m.ingredient_id WHERE {WHERE}",
    f"SELECT m.id,m.created_at,m.ingredient_id,i.name,m.lot_id,m.delta,m.reason,m.unit_snapshot AS unit,u.username AS actor_name FROM stock_movements m JOIN ingredients i ON i.id=m.ingredient_id LEFT JOIN app_users u ON u.id=m.actor_id WHERE {WHERE} ORDER BY m.created_at DESC,m.id DESC LIMIT %s OFFSET %s",
    f"SELECT m.ingredient_id,i.name,m.unit_snapshot AS unit,m.reason, count(*) AS count,sum(m.delta) AS amount FROM stock_movements m JOIN ingredients i ON i.id=m.ingredient_id WHERE {WHERE} GROUP BY m.ingredient_id,i.name,m.unit_snapshot,m.reason ORDER BY i.name,m.unit_snapshot,m.reason",
]
known = ['ingredients', 'inventory_lots', 'storage_locations', 'stock_usages', 'usage_lot_allocations', 'stock_movements', 'stock_adjustments',
         'ingredient_unit_changes', 'app_users']


def ordered_calls(fn):
    calls = [n for n in ast.walk(nodes[fn]) if isinstance(n, ast.Call)]
    return sorted(calls, key=lambda n: (n.lineno, n.col_offset))


def sql_text(arg):
    """execute()의 첫 인자에서 SQL 문자열을 꺼낸다. f-string은 {TODAY_SQL} 같은 이름을 그대로 남긴다."""
    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
        return arg.value
    if isinstance(arg, ast.JoinedStr):
        return ''.join(v.value if isinstance(v, ast.Constant) else '{' + ast.unparse(v.value) + '}' for v in arg.values)
    return None


def statements(fn):
    """소스 순서대로 SQL 문을 모은다. 공유 보조 함수 호출은 ('CALL', 이름)으로 남긴다."""
    result = []
    for n in ordered_calls(fn):
        if isinstance(n.func, ast.Attribute) and n.func.attr == 'execute' and n.args and (text := sql_text(n.args[0])):
            sql = ' '.join(text.split())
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
    has_header = any(isinstance(d, ast.Call) and isinstance(d.func, ast.Name) and d.func.id == 'Header' for d in node.args.defaults + node.args.kw_defaults if d)
    if any(isinstance(a.annotation, ast.Name) and a.annotation.id in classes for a in node.args.args) or fn in ('report_movements', 'ingredient_analysis') or has_header:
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
    if fn == SHARED:
        return '반환값 없음 (내부 함수)'
    if fn == 'me':
        return '로그인한 사용자 ID (내부 함수)'
    return '요청 통과 또는 401/403'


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
        extra = '; 총재고 일치는 COMMIT 시 지연 제약 트리거가 검사' if re.search(r'INTO (inventory_lots|ingredients)\(', s) else ''
        return 'INSERT: PK·UNIQUE·FK(복합 FK 포함)·CHECK 제약 검사' + extra
    if s.startswith('UPDATE') and re.search(r'SET (stock|remaining)=', s):
        return 'PK 인덱스로 한 행 갱신; 총재고 일치는 COMMIT 시 지연 제약 트리거가 검사'
    if 'WITH period AS' in s:
        return 'CTE 4개(period·owned·flows·usable). owned는 idx_ingredients_owner, flows는 idx_movements_ingredient_created, usable은 idx_inventory_lots_fifo 후보 — 설계 근거'
    if 'LIMIT %s OFFSET' in s and 'm.created_at >= %s' in s:
        return f'idx_movements_created_id (created_at DESC, id DESC). {BENCH} 비교 2: 인덱스 없음 Seq Scan+Sort 1.517ms·버퍼 310 → Index Scan 0.019ms·버퍼 3'
    if 'count(*) AS n FROM stock_movements' in s or 'cardinality' in s:
        return 'idx_movements_created_id (기간 조건) — 설계 근거'
    if 'GROUP BY m.ingredient_id' in s:
        return 'idx_movements_created_id + Hash Join + HashAggregate 예상 — 설계 근거'
    if 'id IN (SELECT ingredient_id FROM inventory_lots' in s:
        return 'idx_inventory_lots_expiry (owner_id, expires_on) WHERE remaining>0로 계정의 만료 로트 확인 — 설계 근거'
    if re.search(r'FROM inventory_lots WHERE ingredient_id=%s AND remaining>0', s):
        return f'idx_inventory_lots_fifo (ingredient_id, received_at, id) WHERE remaining>0. {BENCH} 비교 4: 인덱스 없음 Seq Scan 2.182ms·버퍼 858 → Bitmap Index Scan 0.023ms·버퍼 5'
    if 'WHERE m.ingredient_id=%s' in s:
        return f'idx_movements_ingredient_created (ingredient_id, created_at DESC). {BENCH} 비교 3(재료 1개의 30일 이력): 인덱스 없음 Seq Scan 1.566ms·버퍼 310 → Bitmap Index Scan 0.177ms·버퍼 118'
    if 'BETWEEN' in s and 'FROM inventory_lots l JOIN' in s:
        return 'idx_inventory_lots_expiry (owner_id, expires_on) WHERE remaining>0 — 설계 근거'
    if 'l.ingredient_id=%s AND l.owner_id=%s' in s:
        return '부분 인덱스 범위 밖(잔량 0 로트 포함) → 재료 1개의 로트만 읽는 Seq/Bitmap Scan 예상 — 설계 근거'
    if 'FROM inventory_lots l JOIN ingredients i' in s:
        return 'idx_inventory_lots_expiry의 선두 열 owner_id 후보, 계정 전체 목록이라 Seq Scan 예상 — 설계 근거'
    if 'LEFT JOIN inventory_lots l' in s:
        return '계정의 전체 재료 GROUP BY 집계 → idx_ingredients_owner + Hash Join 예상 — 설계 근거'
    if 'FROM stock_usages u JOIN ingredients i' in s:
        return 'idx_stock_usages_created (created_at DESC, id DESC) + 계정 조건 필터 — 설계 근거'
    if 'request_key=%s' in s:
        t = next(t for t in ('inventory_lots', 'stock_usages', 'stock_adjustments') if t in s)
        return f'UNIQUE 인덱스 {t}_request_key_key'
    if 'FROM app_users WHERE username' in s:
        return 'UNIQUE 인덱스 app_users_username_key (행이 적으면 Seq Scan 선택)'
    if 'FROM storage_locations WHERE owner_id=%s AND name' in s:
        return 'UNIQUE 인덱스 storage_locations_owner_id_name_key (owner_id, name)'
    if 'FROM inventory_lots WHERE location_id' in s:
        return 'idx_inventory_lots_location (location_id) WHERE remaining>0, LIMIT 1로 조기 종료'
    if 'usage_lot_allocations a JOIN stock_usages u ON u.id=a.usage_id WHERE a.lot_id' in s:
        return 'PK(usage_id, lot_id)의 선두 열이 아니라 lot_id 조건은 Seq Scan 예상 — 설계 근거'
    if re.search(r'WHERE a\.usage_id=%s', s):
        return 'PK(usage_id, lot_id) 선두 열 조건 + inventory_lots_pkey'
    if re.search(r'WHERE (\w+\.)?id=%s', s):
        table = next((t for t in known if re.search(r'\b(FROM|UPDATE|INTO)\s+' + t + r'\b', s)), '')
        return f'PK 인덱스 {table}_pkey' if table else 'PK 인덱스'
    if re.search(r'FROM (storage_locations|ingredients) WHERE owner_id=%s', s):
        return 'UNIQUE (owner_id, name) 인덱스의 선두 열 owner_id — 설계 근거'
    if 'ORDER BY id' in s or 'ORDER BY a.created_at' in s:
        return '소규모 목록 조회 → Seq Scan/정렬 허용 — 설계 근거'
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

# ---- 데이터 사전: sql/schema.sql의 CREATE TABLE을 파싱한다 ----
TABLE_DESC = {
    'app_users': '로그인 계정과 역할 (재고 소유자이자 처리자)',
    'storage_locations': '계정별 보관 위치 목록 (로트가 FK로 참조)',
    'ingredients': '계정별 식재료 기준 정보와 총 재고',
    'inventory_lots': '입고 단위(로트)별 잔량·유통기한·보관 위치',
    'stock_usages': '출고(사용) 요청 기록',
    'usage_lot_allocations': '출고가 각 로트에서 차감한 양 (출고–로트 다대다 해소)',
    'stock_adjustments': '재고 실사로 로트 잔량을 조정한 기록',
    'stock_movements': '모든 재고 변동의 원장 (입고·폐기·출고·취소·조정)',
    'ingredient_unit_changes': '재료 단위 변경 이력',
}
COL_DESC = {
    'id': '대리 기본키 (자동 증가)',
    'owner_id': '소유 계정 (재고를 관리하는 사용자)',
    'request_key': '요청 키 (재시도 시 중복 처리 방지)', 'request_hash': '요청 내용 해시 (같은 키의 다른 내용 감지)',
    'created_at': '기록 시각', 'unit_snapshot': '기록 당시 단위 (트리거 capture_history_unit가 채움)', 'note': '메모',
    'status': '상태 (CONFIRMED 확정 / CANCELLED 취소)', 'cancelled_at': '취소 시각; 확정 상태면 NULL', 'policy': '로트 차감 순서 (FIFO 입고순 / FEFO 유통기한순)',
    ('app_users', 'username'): '로그인 아이디', ('app_users', 'password_hash'): 'PBKDF2-SHA256 비밀번호 해시',
    ('app_users', 'role'): '역할 (admin 관리자·사장 / staff 재고 담당자·직원)', ('app_users', 'active'): '계정 사용 여부',
    ('app_users', 'created_at'): '가입 시각',
    ('storage_locations', 'name'): '보관 위치 이름',
    ('ingredients', 'name'): '재료 이름', ('ingredients', 'unit'): '수량 단위 (g, ml, 개 등)',
    ('ingredients', 'stock'): '총 재고 = 로트 잔량 합계 (의도적 파생 속성)', ('ingredients', 'threshold'): '재고 부족 판정 기준량',
    ('ingredients', 'archived_at'): '삭제(보관 처리) 시각; NULL이면 사용 중', ('ingredients', 'unit_revision'): '단위 변경 버전 (동시 변경 감지용 낙관적 잠금)',
    ('inventory_lots', 'ingredient_id'): '로트의 재료', ('inventory_lots', 'location_id'): '보관 위치',
    ('inventory_lots', 'received_at'): '입고 시각 (FIFO 순서 기준)', ('inventory_lots', 'received_by'): '입고 처리자',
    ('inventory_lots', 'expires_on'): '유통기한 (FEFO 순서 기준); NULL이면 기한 없음',
    ('inventory_lots', 'initial_amount'): '입고 수량', ('inventory_lots', 'remaining'): '현재 잔량',
    ('stock_usages', 'ingredient_id'): '출고한 재료', ('stock_usages', 'amount'): '출고 수량',
    ('stock_usages', 'used_by'): '출고 처리자', ('stock_usages', 'cancelled_by'): '취소 처리자; 확정 상태면 NULL',
    ('usage_lot_allocations', 'usage_id'): '출고', ('usage_lot_allocations', 'lot_id'): '차감한 로트', ('usage_lot_allocations', 'amount'): '이 로트에서 차감한 양',
    ('stock_adjustments', 'ingredient_id'): '조정한 재료', ('stock_adjustments', 'lot_id'): '조정한 로트',
    ('stock_adjustments', 'before_amount'): '실사 전 로트 잔량', ('stock_adjustments', 'after_amount'): '실사로 확인한 잔량',
    ('stock_adjustments', 'reason'): '조정 사유', ('stock_adjustments', 'adjusted_by'): '실사 처리자',
    ('stock_movements', 'ingredient_id'): '변동된 재료', ('stock_movements', 'lot_id'): '변동된 로트 (해당 시)', ('stock_movements', 'usage_id'): '관련 출고 (출고·취소 시)',
    ('stock_movements', 'delta'): '재고 변화량 (+ 증가 / - 감소)', ('stock_movements', 'reason'): '변동 유형',
    ('stock_movements', 'actor_id'): '처리자; 서버 자동 폐기(DISPOSE)만 NULL',
    ('ingredient_unit_changes', 'ingredient_id'): '단위를 바꾼 재료', ('ingredient_unit_changes', 'old_unit'): '변경 전 단위', ('ingredient_unit_changes', 'new_unit'): '변경 후 단위',
    ('ingredient_unit_changes', 'old_stock'): '변경 시점 재고 (변경 전)', ('ingredient_unit_changes', 'new_stock'): '변경 시점 재고 (수량 환산 없음)',
    ('ingredient_unit_changes', 'changed_by'): '변경 처리자', ('ingredient_unit_changes', 'changed_at'): '변경 시각',
}
COL_NOTE = {
    ('ingredients', 'stock'): '지연 제약 트리거(check_stock_matches_lots)가 COMMIT 시 로트 잔량 합계와 같은지 검사',
    ('inventory_lots', 'owner_id'): '재료·보관 위치와 같은 계정이어야 함 (복합 FK)',
    ('inventory_lots', 'location_id'): '등록되지 않은 위치나 다른 계정의 위치는 FK가 거부',
    ('inventory_lots', 'remaining'): '바뀌면 지연 제약 트리거가 총재고와 일치하는지 검사',
    ('stock_movements', 'actor_id'): "CHECK (reason='DISPOSE' OR actor_id IS NOT NULL)",
    ('stock_usages', 'cancelled_by'): "CHECK ((status='CANCELLED') = (cancelled_by IS NOT NULL))",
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
    sql = re.sub(r'--[^\n]*', '', sql)
    tables, extra = {}, {}
    for stmt in (s.strip() for s in sql.split(';')):
        flat = ' '.join(stmt.split())
        if m := re.match(r'CREATE TABLE (?:IF NOT EXISTS )?(\w+) \((.*)\)$', flat):
            t = m[1]; tables[t] = []; extra[t] = []
            for part in split_top(m[2]):
                up = part.upper()
                cols_of = lambda p: re.findall(r'\w+', p[p.index('(') + 1:p.index(')')])
                if up.startswith('PRIMARY KEY'):
                    for c in tables[t]:
                        if c['col'] in cols_of(part):
                            c['keys'].insert(0, 'PK(복합)'); c['null'] = False
                elif up.startswith('UNIQUE'):
                    extra[t].append('UNIQUE (' + ', '.join(cols_of(part)) + ')')
                elif up.startswith('FOREIGN KEY'):
                    m2 = re.match(r'FOREIGN KEY \(([^)]*)\) REFERENCES (\w+)\(([^)]*)\)', part)
                    src = [x.strip() for x in m2[1].split(',')]
                    extra[t].append(f'FK ({m2[1]}) → {m2[2]}({m2[3]})')
                    for c in tables[t]:
                        if c['col'] in src:
                            c['keys'].append(f'복합 FK → {m2[2]}({m2[3]})')
                elif up.startswith('CHECK'):
                    extra[t].append('CHECK ' + '; '.join(checks_in(part)))
                else:
                    tables[t].append(parse_column(t, part))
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
query_ids = {}
for i, (fns, reqs) in enumerate(functions, 1):
    fid = f'FUNC-{i:02}'
    ids, notes = [], []
    for fn in fns:
        stmts = REPORT_SQL if fn == 'report_movements' else statements(fn)
        for sql in stmts:
            if isinstance(sql, tuple):
                notes.append(f'먼저 {func_id[SHARED]}(dispose_expired)를 별도 트랜잭션으로 호출')
                continue
            qnumber += 1; qid = f'QRY-{qnumber:03}'; ids.append(qid); query_ids.setdefault(fn, []).append(qid)
            tables = ', '.join(t for t in known if re.search(r'\b' + t + r'\b', sql)) or '없음'
            remark = ('재료·유형 조건은 선택 시 AND로 추가, 정렬 방향은 선택값 (모두 매개변수 바인딩)' if fn == 'report_movements'
                      else '여러 함수가 공유 (FUNC 참조)' if fn == SHARED
                      else 'TODAY_SQL = 한국 날짜 (now() AT TIME ZONE \'Asia/Seoul\')::date' if '{TODAY_SQL}' in sql else '')
            query_rows.append([qid, fn, sql.split()[0], sql, fid, tables, lock_note(sql, fn), index_note(sql), remark])
    feats = ', '.join(f'FEAT-{r:02}' for r in reqs)
    desc = ' / '.join(requirements[r - 1][0] for r in reqs)
    codes = sorted(set().union(*(errors(fn) for fn in fns)))
    ret = ' / '.join(success(fn) for fn in fns) + ('; 오류 ' + ', '.join(str(c) for c in codes) if codes else '')
    if fns == ['report_movements']:
        notes.append('두 기능(변동 조회, 재료별 집계)이 같은 API 응답의 items/summary를 사용')
    if fns[0] == SHARED:
        notes.append('호출: alerts, create_usage, lots, ingredients, storage_lots (로그인한 계정 재고만)')
    if fns == ['me']:
        notes.append('모든 재고 API가 이 값으로 owner_id 조건을 붙임. DB 쪽은 복합 FK (ingredient_id, owner_id), (location_id, owner_id)로 보장')
    wb['Function'].append([fid, ' / '.join(fns), '\n'.join(signature(fn) for fn in fns), desc, feats, ', '.join(ids) if ids else '없음', ret, 'backend/fresh_main.py', '; '.join(notes)])
for row in query_rows:
    wb['Query'].append(row)

run = 'backend 폴더, TEST_DATABASE_URL=격리 DB: python -m pytest tests/test_fresh.py::'
tests = [
    ('REQ-09', '단위 변경과 이력 단위 유지', 'test_unit_change_keeps_numbers_and_preserves_history_units', '수량 환산 없이 단위 변경, 과거 이력은 g 유지, 옛 단위 버전 출고 409', '재고 170 유지, 단위 개, 과거 이력 g, 옛 버전 409'),
    ('REQ-09', '동시 단위 변경', 'test_simultaneous_unit_changes_reject_stale_version', '같은 버전으로 단위 변경 2건 동시 요청 → 1건만 성공', '200 1건, 409 1건'),
    ('REQ-24', '삭제 후 복구', 'test_archived_ingredient_can_be_restored_without_losing_inventory_or_history', '보관 처리하면 목록에서 빠지고 입고 409, 복구하면 재고·이력 그대로', '재고 170 유지, 복구 후 취소로 200, 재복구 409'),
    ('REQ-20', 'AI 키 없음', 'test_ai_search_missing_key_is_explicit', 'GEMINI_API_KEY가 없으면 503', '503'),
    ('REQ-20', 'AI 응답 검증', 'test_ai_search_validates_model_response', '등록되지 않은 재료 ID 응답은 503, 이력 질문은 DB 값으로 답변, 등록 제안은 DB 변경 없음', '모든 기대값 일치'),
    ('REQ-19', '잔량 있는 로트만', 'test_storage_lots_returns_only_remaining_lots', '잔량 0 로트는 보관 로트 목록에서 제외', '로트 2만 표시, 상태 EXPIRING'),
    ('REQ-15, REQ-16, REQ-02', '보관 위치 관리와 입고', 'test_storage_location_configuration_and_receipt', '위치 추가·중복 409, 그 위치로 입고, 재고 있는 위치 삭제 409, 없는 위치 입고 422, 빈 위치 삭제 200', '모든 응답 코드 일치'),
    ('REQ-05', '실사 기록과 재시도', 'test_count_is_audited_idempotent_and_rejects_stale_values', '같은 요청 키 재시도는 같은 ID, 바뀐 확인 수량 409, 입고량 초과 422', '총 재고 175, 조정 이력 1건'),
    ('REQ-05', '동시 실사', 'test_simultaneous_counts_only_one_succeeds', '같은 로트에 같은 확인 수량으로 실사 2건 동시 제출 → 1건만 성공', '201 1건, 409 1건'),
    ('REQ-05, REQ-04', '실사와 출고 취소 공간', 'test_count_preserves_space_for_usage_cancellation', '취소 시 복구될 양을 포함해 입고량을 넘는 실사는 422', '422 후 201, 취소 후 로트 90'),
    ('REQ-05', '실사 오류 롤백', 'test_count_rolls_back_if_movement_fails', '조정 이력 INSERT 오류 시 로트·총 재고·실사 기록 모두 롤백', '로트 100, 총 200, 조정 0건'),
    ('REQ-03', 'FIFO·FEFO', 'test_fifo_fefo', 'FIFO는 먼저 입고한 로트, FEFO는 먼저 만료되는 로트에서 차감', '정책별로 기대한 로트에 배정됨'),
    ('REQ-22', '총재고 불일치 저장 거부 (DB)', 'test_db_rejects_stock_that_differs_from_lot_total', '총재고만 또는 로트만 바꾸면 COMMIT 시 CheckViolation, 둘을 함께 바꾸면 허용', 'CheckViolation 2건, 함께 바꾼 뒤 190'),
    ('REQ-21, REQ-25', '가입·로그인·권한·새 계정', 'test_account_login_and_server_role_checks', '미로그인 401, 잘못된 관리자 코드 403, 중복 아이디 409, 담당자의 관리자 API 403, 새 계정은 빈 재고와 기본 위치 4곳, 비밀번호 해시 저장', '모든 응답 코드 일치, 저장값 pbkdf2_sha256$… 형식'),
    ('REQ-07, REQ-08', '검색과 집계', 'test_reports_filter_pagination_and_unit_separation', '기간·재료·유형 필터 2건, 페이지 분리, 합계 -30g, 잘못된 기간 422', '2건, 페이지별 1건, 합계 -30g, 422'),
    ('REQ-01, REQ-02, REQ-03', '잘못된 입력 (API)', 'test_invalid_api_inputs_are_rejected_without_changes', '음수 수량·지난 유통기한·없는 위치·요청 키 없는 입고 422, 없는 재료 404, 중복 이름 409, 빈 이름 422, 0 출고 422, 재고 초과 409; DB 변경 없음', '모든 응답 코드 일치; 재고 200, 로트 2개, 출고 0건, 변동 0건 유지'),
    ('REQ-02, REQ-03, REQ-25', '무결성 제약 위반 (DB)', 'test_db_constraints_reject_invalid_rows', 'SQL 직접 실행 시 CHECK(음수 수량, 잔량>입고량, 음수 재고, 정책 LIFO, 처리자 없는 변동)·NOT NULL(출고자)·FK(없는 재료, 다른 계정·없는 보관 위치)·UNIQUE(중복 이름, 중복 입고 요청 키) 위반 예외', '예외 11건 모두 발생, 데이터 변경 없음'),
    ('REQ-03, REQ-04', '동시 출고와 취소', 'test_concurrent_and_cancel', '유효 재고 200g에 150g 출고 2건 동시 요청 → 성공 1건, 부족 1건; 취소 후 200g', '201 1건, 409 1건; 취소 후 200g, 두 번째 취소 409'),
    ('REQ-03', '재시도와 오류 롤백', 'test_retry_and_error_rollback', '같은 요청 키 재시도는 1건만 기록, 다른 내용은 409; 이력 INSERT 오류 시 재고 유지', '재시도 같은 ID, 다른 내용 409, 강제 오류 후 190 유지'),
    ('REQ-04', '만료 로트 취소', 'test_cancel_usage_discards_expired_allocation_only', '취소 시 만료된 로트 배정량은 폐기, 유효 로트만 복구', '총 100, 로트1 0, 로트2 100, 폐기 -100'),
    ('REQ-06', '임박 알림', 'test_alert_lots', '오늘 만료 TODAY, 3일 이내 SOON, 보관 위치 이름 표시', '(1, TODAY, 냉장고), (2, SOON, 냉장고)'),
    ('REQ-25', '사용자별 재고 분리', 'test_inventory_is_separated_per_user', '다른 계정의 재료·로트·이력은 보이지 않고 출고·실사·입고·취소는 404; 같은 이름 재료를 따로 등록해 관리', '모든 조회 빈 목록, 변경 404, 각 계정 재고 30 / 190'),
    ('REQ-02', '입고 재시도', 'test_receipt_is_idempotent', '같은 요청 키 입고 재전송은 같은 로트(replayed), 다른 내용·다른 계정은 409', '재고 250, 입고 이력 1건'),
    ('REQ-02', '동시 같은 입고', 'test_simultaneous_same_receipt_is_saved_once', '같은 요청 키 입고 4건 동시 요청 → 로트 1개만 생성', '모두 200, 로트 ID 1개, 로트 수 3'),
    ('REQ-03, REQ-04, REQ-05, REQ-12', '처리자 기록', 'test_usage_and_count_record_who_processed_them', '출고자·취소자·실사자·입고자 이름 표시, 자동 폐기 외 처리자 없는 변동 0건', '모두 owner1, 0건'),
    ('REQ-26', 'CTE 분석', 'test_ingredient_analysis_cte_report', '30일 입고 200·사용 30 → 일평균 1, 남은 일수 170; 다른 계정은 빈 결과', '기대값 일치, 다른 계정 []'),
]
for n, (req, name, method, expected, actual) in enumerate(tests, 1):
    wb['Test'].append([f'TEST-{n:02}', req, name, run + method, expected, actual, '통과', f'{TEST_DATE} {TEST_ENV}, 격리 테스트 DB'])
# 자동 테스트 밖에서 직접 실행해 확인한 상황
live = [
    ('공통', '빈 DB 재현', 'psql -f sql/schema.sql → psql -f sql/seed.sql (빈 DB)', '오류 없이 테이블 9개가 만들어지고 두 계정의 초기 데이터가 입력됨',
     'demo_staff 재료 8종·demo_owner 3종, 로트 15, 출고 9, 실사 1, 변동 이력 26, 총재고 불일치 0'),
    ('REQ-26', 'CTE 분석 질의', 'psql -v owner=demo_staff -f sql/analysis_queries.sql (demo_owner도 실행)', '3개 질의(재료 분석, 재귀 CTE 7일 재고, 처리자별 업무량)가 실행됨', '두 계정 모두 오류 없이 결과 출력'),
    ('REQ-07, REQ-03', '인덱스 성능 3종 (실행 계획)', 'psql -f sql/bench_explain.sql', '인덱스를 쓰면 Seq Scan이 Index/Bitmap Scan으로 바뀌고 읽는 버퍼가 줄어듦',
     '기간 조회 버퍼 310 → 3 (1.517 → 0.019ms), 재료 이력 310 → 118 (1.566 → 0.177ms), FIFO 로트 858 → 5 (2.182 → 0.023ms)'),
    ('공통', '기존 DB 마이그레이션', '변경 전 schema·seed DB에 psql -f sql/migrations/per_user_inventory_migration.sql', '구조가 새 schema.sql과 같아지고 기존 재고는 첫 관리자 소유가 됨',
     '열·제약·인덱스·트리거·RLS 동일, 불일치 0; 예약 행이 남아 있으면 아무것도 바꾸지 않고 중단'),
    ('REQ-25, REQ-02', '실행 중 API: 계정 분리와 입고 재전송', 'uvicorn 실행 후 demo_staff·demo_owner로 로그인해 API 호출', '다른 계정 재고 조회 불가, 같은 키 입고 1번만 반영, 키 없는 입고 422',
     'demo_owner가 본 demo_staff 로트 [], 출고 404; 입고 재전송 replayed=true; 422'),
    ('REQ-03', '동시 출고 시연', 'python scripts/demo_concurrent_usage.py --user demo_staff', '150g 출고 2건 동시 요청 중 1건만 성공', '201 1건, 409 1건, 최종 50g, 불일치 0'),
    ('REQ-10, REQ-02', '화면 확인', 'npm run build; 브라우저에서 demo_staff 로그인', '출고 이력에 처리자 열 표시, 입고 저장 시 요청 키 헤더 전송', '처리자 demo_staff 표시, 입고 200 (토마토 400 → 500g)'),
]
for req, name, how, expected, actual in live:
    wb['Test'].append([f"TEST-{wb['Test'].max_row - 2:02}", req, name, how, expected, actual, '통과', f'{TEST_DATE} {TEST_ENV}'])

dd_rows = data_dictionary()
dd = wb['DataDictionary']
dd['A1'] = '데이터 사전 (sql/schema.sql 기준; NULL 허용 Y/N; 테이블 행의 제약조건 열은 테이블 수준 UNIQUE·FK·CHECK)'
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
print('saved', out, len(functions), 'functions', qnumber, 'queries', len(tests) + len(live), 'tests', len(dd_rows), 'dictionary rows')
print('report_movements', query_ids.get('report_movements'), 'create_usage', query_ids.get('create_usage'), 'movements', query_ids.get('movements'))
