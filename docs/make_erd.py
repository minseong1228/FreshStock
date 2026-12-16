"""FreshStock ERD PDF 생성 스크립트.

사용법: python docs/make_erd.py [출력 경로]
기본 출력: docs/FreshStock_erd.pdf
필요 패키지: reportlab, Windows 맑은 고딕 글꼴
"""
import sys
from pathlib import Path
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A3, landscape
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

pdfmetrics.registerFont(TTFont('Malgun', r'C:\Windows\Fonts\malgun.ttf'))
pdfmetrics.registerFont(TTFont('MalgunBd', r'C:\Windows\Fonts\malgunbd.ttf'))
out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / 'FreshStock_erd.pdf'
c = canvas.Canvas(str(out), pagesize=landscape(A3))
W, H = landscape(A3)
GREEN = (.09, .25, .19)
LINE = (.25, .38, .30)


def Y(top):
    """위에서부터 잰 좌표를 reportlab 좌표로 바꾼다."""
    return H - top


def title(text, note):
    c.setFillColorRGB(0, 0, 0)
    c.setFont('MalgunBd', 18); c.drawString(28, Y(36), text)
    c.setFont('Malgun', 9); c.drawString(28, Y(54), note)


def box(x, top, width, name, lines, ghost=False):
    height = 25 + 13 * len(lines)
    c.setLineWidth(1)
    c.setStrokeColorRGB(*((.6, .6, .6) if ghost else LINE))
    c.setFillColorRGB(*((.97, .97, .97) if ghost else (.95, .97, .95)))
    c.rect(x, Y(top + height), width, height, fill=1, stroke=1)
    c.setFillColorRGB(*((.55, .55, .55) if ghost else GREEN))
    c.rect(x, Y(top + 22), width, 22, fill=1, stroke=0)
    c.setFillColorRGB(1, 1, 1); c.setFont('MalgunBd', 10); c.drawString(x + 6, Y(top + 15), name)
    c.setFillColorRGB(*((.4, .4, .4) if ghost else (0, 0, 0))); c.setFont('Malgun', 8)
    for i, line in enumerate(lines):
        c.drawString(x + 6, Y(top + 35 + 13 * i), line)
    return top + height


def path(points, style='solid'):
    """points: (x, top) 꺾은선. solid=필수 FK, dash=NULL 허용 FK, dot=FK 아님(이름 참조)."""
    c.setStrokeColorRGB(*LINE); c.setLineWidth(1.2 if style == 'solid' else 1)
    c.setDash(*({'solid': ([], 0), 'dash': ([5, 3], 0), 'dot': ([1.5, 2.5], 0)}[style]))
    p = c.beginPath(); p.moveTo(points[0][0], Y(points[0][1]))
    for x, t in points[1:]:
        p.lineTo(x, Y(t))
    c.drawPath(p, stroke=1, fill=0); c.setDash([], 0)


def label(x, top, text):
    c.setFillColorRGB(.6, .1, .1); c.setFont('MalgunBd', 9); c.drawString(x, Y(top), text)
    c.setFillColorRGB(0, 0, 0)


def legend(top):
    c.setFont('Malgun', 9)
    for i, (style, text) in enumerate([('solid', '필수 관계 (FK NOT NULL)'), ('dash', '선택 관계 (FK NULL 허용)'), ('dot', '이름으로 참조 (FK 아님, 응용 프로그램이 검증)')]):
        x = 28 + i * 260
        path([(x, top), (x + 40, top)], style)
        c.drawString(x + 48, Y(top + 3), text)
    label(28 + 3 * 260, top + 3, '1 / N / 0..1')
    c.setFont('Malgun', 9); c.drawString(28 + 3 * 260 + 75, Y(top + 3), '= 관계의 카디널리티')


# ---------- 1쪽: 핵심 스키마 ----------
title('FreshStock ERD - 핵심 스키마', 'PK: 기본키 / FK: 외래키. 모든 FK 관계를 선으로 표시했다. reservation_id의 대상(reservations)은 2쪽, app_users는 3쪽.')

ing_bottom = box(470, 90, 250, 'ingredients', ['PK id', 'name UNIQUE, unit', 'stock, threshold, unit_revision', 'archived_at (NULL 허용: 보관 처리 시각)'])
uc_bottom = box(40, 260, 200, 'ingredient_unit_changes', ['PK id', 'FK ingredient_id → ingredients.id', 'old_unit, new_unit', 'old_stock, new_stock, changed_at'])
adj_bottom = box(266, 260, 200, 'stock_adjustments', ['PK id', 'FK ingredient_id → ingredients.id', 'FK lot_id → inventory_lots.id', 'before_amount, after_amount, reason', 'request_key UNIQUE, request_hash', 'created_at, unit_snapshot'])
lot_bottom = box(492, 260, 200, 'inventory_lots', ['PK id', 'FK ingredient_id → ingredients.id', 'received_at, expires_on (NULL 허용)', 'location (보관 위치 이름)', 'initial_amount, remaining'])
use_bottom = box(718, 260, 200, 'stock_usages', ['PK id', 'FK ingredient_id → ingredients.id', 'amount, policy, request_key UNIQUE', 'request_hash, note, status', 'created_at, cancelled_at, unit_snapshot'])
mov_bottom = box(956, 260, 210, 'stock_movements', ['PK id', 'FK ingredient_id → ingredients.id', 'FK lot_id → inventory_lots.id (NULL)', 'FK usage_id → stock_usages.id (NULL)', 'FK reservation_id → reservations.id (NULL)', 'delta, reason, created_at, unit_snapshot'])
alloc_bottom = box(605, 450, 200, 'usage_lot_allocations', ['PK/FK usage_id → stock_usages.id', 'PK/FK lot_id → inventory_lots.id', 'amount'])
loc_bottom = box(40, 450, 200, 'storage_locations', ['PK id', 'name UNIQUE'])

# ingredients 1 : N 하위 테이블 (바깥쪽 테이블일수록 얕은 통로를 사용해 선이 교차하지 않는다)
path([(490, ing_bottom), (490, 195), (140, 195), (140, 260)]); label(494, ing_bottom + 12, '1'); label(144, 254, 'N')
path([(520, ing_bottom), (520, 225), (366, 225), (366, 260)]); label(524, ing_bottom + 12, '1'); label(370, 254, 'N')
path([(592, ing_bottom), (592, 260)]); label(596, ing_bottom + 12, '1'); label(596, 254, 'N')
path([(670, ing_bottom), (670, 225), (818, 225), (818, 260)]); label(658, ing_bottom + 12, '1'); label(822, 254, 'N')
path([(700, ing_bottom), (700, 195), (1061, 195), (1061, 260)]); label(704, ing_bottom + 12, '1'); label(1065, 254, 'N')

# inventory_lots 1 : N stock_adjustments
path([(466, 300), (492, 300)]); label(469, 296, 'N'); label(484, 296, '1')
# stock_usages 0..1 : N stock_movements (usage_id NULL 허용)
path([(918, 300), (956, 300)], 'dash'); label(920, 296, '0..1'); label(946, 296, 'N')
# stock_usages 1 : N usage_lot_allocations N : 1 inventory_lots
path([(640, lot_bottom), (640, 450)]); label(644, lot_bottom + 12, '1'); label(644, 444, 'N')
path([(770, use_bottom), (770, 450)]); label(774, use_bottom + 12, '1'); label(774, 444, 'N')
# inventory_lots 0..1 : N stock_movements (lot_id NULL 허용)
path([(1012, mov_bottom), (1012, 545), (530, 545), (530, lot_bottom)], 'dash'); label(1016, mov_bottom + 12, 'N'); label(534, lot_bottom + 12, '0..1')
# storage_locations.name ← inventory_lots.location (FK 아님)
path([(240, 470), (510, 470), (510, lot_bottom)], 'dot')
c.setFont('Malgun', 8); c.drawString(250, Y(464), 'name = location (이름 참조, FK 아님)')

legend(600)
c.setFont('Malgun', 9)
for i, line in enumerate([
        '관계: ingredients 1 : N inventory_lots / stock_usages / stock_movements / stock_adjustments / ingredient_unit_changes',
        'stock_usages 1 : N usage_lot_allocations N : 1 inventory_lots (출고와 로트의 다대다 관계를 배정 테이블로 분해), inventory_lots 1 : N stock_adjustments',
        'stock_movements의 lot_id, usage_id, reservation_id는 NULL 허용(입고·폐기·조정 이력은 출고와 무관). ingredients.stock은 로트 잔량 합계를 저장하는 의도적 파생 속성.',
        '주요 CHECK: stock ≥ 0, initial_amount > 0, 0 ≤ remaining ≤ initial_amount, policy ∈ {FIFO, FEFO}, status ∈ {CONFIRMED, CANCELLED}, delta ≠ 0']):
    c.drawString(28, Y(650 + 16 * i), line)
c.showPage()

# ---------- 2쪽: 호환용 예약 테이블 ----------
title('FreshStock ERD - 호환용 예약 테이블', '예약 화면은 웹에서 제거했으나 테이블과 API는 하위 호환을 위해 스키마에 남아 있다. 회색 박스는 1쪽 테이블.')
slot_bottom = box(40, 100, 230, 'pickup_slots', ['PK id', 'starts_at UNIQUE, ends_at', 'capacity, reserved'])
res_bottom = box(330, 100, 270, 'reservations', ['PK id', 'FK slot_id → pickup_slots.id', 'FK ingredient_id → ingredients.id', 'amount, policy, note', 'request_key UNIQUE, request_hash', 'status, created_at, cancelled_at', 'unit_snapshot'])
ra_bottom = box(660, 100, 280, 'reservation_lot_allocations', ['PK/FK reservation_id → reservations.id', 'PK/FK lot_id → inventory_lots.id', 'amount'])
box(40, 330, 230, 'stock_movements (1쪽)', ['FK reservation_id (NULL)'], ghost=True)
box(400, 330, 200, 'ingredients (1쪽)', ['PK id'], ghost=True)
box(700, 330, 200, 'inventory_lots (1쪽)', ['PK id'], ghost=True)
path([(270, 130), (330, 130)]); label(274, 126, '1'); label(320, 126, 'N')
path([(600, 130), (660, 130)]); label(604, 126, '1'); label(650, 126, 'N')
path([(480, 330), (480, res_bottom)]); label(484, 324, '1'); label(484, res_bottom + 12, 'N')
path([(790, 330), (790, ra_bottom)]); label(794, 324, '1'); label(794, ra_bottom + 12, 'N')
path([(150, 330), (150, 280), (380, 280), (380, res_bottom)], 'dash'); label(154, 324, 'N'); label(384, res_bottom + 12, '0..1')
legend(450)
c.setFont('Malgun', 10)
for i, line in enumerate(['pickup_slots 1 : N reservations, ingredients 1 : N reservations',
                          'reservations 1 : N reservation_lot_allocations N : 1 inventory_lots',
                          'reservations 0..1 : N stock_movements (reservation_id NULL 허용)']):
    c.drawString(28, Y(500 + 20 * i), line)
c.showPage()

# ---------- 3쪽: 사용자 계정 ----------
title('FreshStock ERD - 사용자 계정', '인증·권한용 테이블. 업무 테이블과 FK 관계는 없다.')
box(40, 100, 360, 'app_users', ['PK id  bigint GENERATED ALWAYS AS IDENTITY', 'username  text NOT NULL UNIQUE  CHECK (^[a-z0-9_.-]{3,40}$)',
                                'password_hash  text NOT NULL  (pbkdf2_sha256$600000$salt$digest)', 'role  text NOT NULL  CHECK (role IN (admin, staff))',
                                'active  boolean NOT NULL DEFAULT true', 'created_at  timestamptz NOT NULL DEFAULT now()'])
c.setFont('MalgunBd', 12); c.drawString(460, Y(118), '접근 방식')
c.setFont('Malgun', 10)
for i, line in enumerate(['비밀번호는 사용자별 무작위 salt와 PBKDF2-HMAC-SHA256(600,000회)로 해시해 저장한다.',
                          '관리자 가입은 서버 환경변수 AUTH_ADMIN_CODE 검증이 필요하다.',
                          '보호 API는 요청마다 토큰 검증 후 app_users에서 active와 role을 다시 조회한다.',
                          'RLS를 활성화하고 Supabase Data API 역할에는 직접 접근 권한을 주지 않는다.',
                          '비밀번호 재설정과 MFA는 구현하지 않았다.']):
    c.drawString(460, Y(145 + 20 * i), line)
c.save()
print(out)
