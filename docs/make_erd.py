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
    for i, (style, text) in enumerate([('solid', '필수 관계 (FK NOT NULL)'), ('dash', '선택 관계 (FK NULL 허용)')]):
        x = 28 + i * 260
        path([(x, top), (x + 40, top)], style)
        c.drawString(x + 48, Y(top + 3), text)
    label(28 + 2 * 260, top + 3, '1 / N / 0..1')
    c.setFont('Malgun', 9); c.drawString(28 + 2 * 260 + 75, Y(top + 3), '= 관계의 카디널리티')


# ---------- 1쪽: 재고 스키마 ----------
title('FreshStock ERD - 재고 스키마 (테이블 9개)', 'PK: 기본키 / FK: 외래키. 재고 테이블 사이의 FK를 선으로 표시했다. app_users(계정)와의 관계는 2쪽.')

ing_bottom = box(470, 80, 250, 'ingredients', ['PK id', 'FK owner_id → app_users.id', 'UNIQUE (owner_id, name), UNIQUE (id, owner_id)', 'unit, stock, threshold, unit_revision', 'archived_at (NULL 허용: 보관 처리 시각)'])
uc_bottom = box(40, 260, 200, 'ingredient_unit_changes', ['PK id', 'FK ingredient_id → ingredients.id', 'FK changed_by → app_users.id', 'old_unit, new_unit', 'old_stock, new_stock, changed_at'])
adj_bottom = box(266, 260, 200, 'stock_adjustments', ['PK id', 'FK ingredient_id → ingredients.id', 'FK lot_id → inventory_lots.id', 'FK adjusted_by → app_users.id', 'before_amount, after_amount, reason', 'request_key UNIQUE, request_hash', 'created_at, unit_snapshot'])
lot_bottom = box(492, 260, 200, 'inventory_lots', ['PK id', 'FK (ingredient_id, owner_id)', '    → ingredients(id, owner_id)', 'FK (location_id, owner_id)', '    → storage_locations(id, owner_id)', 'FK received_by → app_users.id', 'received_at, expires_on (NULL 허용)', 'initial_amount, remaining', 'request_key UNIQUE, request_hash'])
use_bottom = box(718, 260, 210, 'stock_usages', ['PK id', 'FK ingredient_id → ingredients.id', 'FK used_by → app_users.id', 'FK cancelled_by → app_users.id (NULL)', 'amount, policy, request_key UNIQUE', 'request_hash, note, status', 'created_at, cancelled_at, unit_snapshot'])
mov_bottom = box(956, 260, 220, 'stock_movements', ['PK id', 'FK ingredient_id → ingredients.id', 'FK lot_id → inventory_lots.id (NULL)', 'FK usage_id → stock_usages.id (NULL)', 'FK actor_id → app_users.id (NULL)', 'delta, reason, created_at, unit_snapshot'])
alloc_bottom = box(605, 450, 200, 'usage_lot_allocations', ['PK/FK usage_id → stock_usages.id', 'PK/FK lot_id → inventory_lots.id', 'amount'])
loc_bottom = box(40, 450, 200, 'storage_locations', ['PK id', 'FK owner_id → app_users.id', 'UNIQUE (owner_id, name)', 'UNIQUE (id, owner_id)'])

# ingredients 1 : N 하위 테이블 (바깥쪽 테이블일수록 얕은 통로를 사용해 선이 교차하지 않는다)
path([(490, ing_bottom), (490, 195), (140, 195), (140, 260)]); label(494, ing_bottom + 12, '1'); label(144, 254, 'N')
path([(520, ing_bottom), (520, 225), (366, 225), (366, 260)]); label(524, ing_bottom + 12, '1'); label(370, 254, 'N')
path([(592, ing_bottom), (592, 260)]); label(596, ing_bottom + 12, '1'); label(596, 254, 'N')
path([(670, ing_bottom), (670, 225), (818, 225), (818, 260)]); label(658, ing_bottom + 12, '1'); label(822, 254, 'N')
path([(700, ing_bottom), (700, 195), (1061, 195), (1061, 260)]); label(704, ing_bottom + 12, '1'); label(1065, 254, 'N')

# inventory_lots 1 : N stock_adjustments
path([(466, 300), (492, 300)]); label(469, 296, 'N'); label(484, 296, '1')
# stock_usages 0..1 : N stock_movements (usage_id NULL 허용)
path([(928, 300), (956, 300)], 'dash'); label(926, 292, '0..1'); label(946, 296, 'N')
# stock_usages 1 : N usage_lot_allocations N : 1 inventory_lots
path([(640, lot_bottom), (640, 450)]); label(644, lot_bottom + 12, '1'); label(644, 444, 'N')
path([(770, use_bottom), (770, 450)]); label(774, use_bottom + 12, '1'); label(774, 444, 'N')
# inventory_lots 0..1 : N stock_movements (lot_id NULL 허용)
path([(1012, mov_bottom), (1012, 545), (530, 545), (530, lot_bottom)], 'dash'); label(1016, mov_bottom + 12, 'N'); label(534, lot_bottom + 12, '0..1')
# storage_locations 1 : N inventory_lots (location_id FK)
path([(240, 470), (510, 470), (510, lot_bottom)]); label(244, 466, '1'); label(514, lot_bottom + 12, 'N')

legend(600)
c.setFont('Malgun', 9)
for i, line in enumerate([
        '관계: ingredients 1 : N inventory_lots / stock_usages / stock_movements / stock_adjustments / ingredient_unit_changes, storage_locations 1 : N inventory_lots',
        'stock_usages 1 : N usage_lot_allocations N : 1 inventory_lots (출고와 로트의 다대다 관계를 배정 테이블로 분해), inventory_lots 1 : N stock_adjustments',
        '로트의 복합 FK는 재료·보관 위치가 로트와 같은 계정 소유임을 DB가 검사한다. ingredients.stock = 로트 잔량 합계는 지연 제약 트리거가 COMMIT 시 강제한다.',
        '주요 CHECK: stock ≥ 0, initial_amount > 0, 0 ≤ remaining ≤ initial_amount, policy ∈ {FIFO, FEFO}, status ∈ {CONFIRMED, CANCELLED}, delta ≠ 0, DISPOSE가 아니면 actor_id 필수']):
    c.drawString(28, Y(650 + 16 * i), line)
c.showPage()

# ---------- 2쪽: 사용자 계정과 소유·처리자 관계 ----------
title('FreshStock ERD - 사용자 계정', '재고는 계정마다 따로 관리한다(owner_id). 입고·출고·취소·실사·단위 변경·변동 이력은 처리한 계정을 FK로 남긴다. 회색 박스는 1쪽 테이블.')
box(40, 100, 380, 'app_users', ['PK id  bigint GENERATED ALWAYS AS IDENTITY', 'username  text NOT NULL UNIQUE  CHECK (^[a-z0-9_.-]{3,40}$)',
                                'password_hash  text NOT NULL  (pbkdf2_sha256$600000$salt$digest)', 'role  text NOT NULL  CHECK (role IN (admin, staff))',
                                'active  boolean NOT NULL DEFAULT true', 'created_at  timestamptz NOT NULL DEFAULT now()'])
refs = [('ingredients', 'owner_id (소유자)', 'solid'), ('storage_locations', 'owner_id (소유자)', 'solid'),
        ('inventory_lots', 'owner_id (소유자), received_by (입고자)', 'solid'), ('stock_usages', 'used_by (출고자), cancelled_by (취소자, NULL)', 'solid'),
        ('stock_adjustments', 'adjusted_by (실사자)', 'solid'), ('ingredient_unit_changes', 'changed_by (변경자)', 'solid'),
        ('stock_movements', 'actor_id (처리자, 자동 폐기는 NULL)', 'dash')]
for i, (name, cols, style) in enumerate(refs):
    top = 90 + 58 * i
    box(700, top, 330, name + ' (1쪽)', ['FK ' + cols], ghost=True)
    path([(420, 150), (560, 150), (560, top + 19), (700, top + 19)], style)
    label(686, top + 15, 'N')
label(424, 146, '1')
legend(530)
c.setFont('Malgun', 10)
for i, line in enumerate(['비밀번호는 사용자별 무작위 salt와 PBKDF2-HMAC-SHA256(600,000회)로 해시해 저장한다.',
                          '관리자(사장) 가입은 서버 환경변수 AUTH_ADMIN_CODE 검증이 필요하다. 재고 담당자(직원)는 코드 없이 가입한다.',
                          '보호 API는 요청마다 토큰 검증 후 app_users에서 active와 role을 다시 조회하고, 그 계정이 소유한 재고만 조회·변경한다.',
                          'RLS를 활성화하고 Supabase Data API 역할에는 직접 접근 권한을 주지 않는다. 비밀번호 재설정과 MFA는 구현하지 않았다.']):
    c.drawString(28, Y(580 + 20 * i), line)
c.save()
print(out)