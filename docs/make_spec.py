import ast
import re
from pathlib import Path
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

root = Path(__file__).resolve().parents[1]
source = (root/'backend/fresh_main.py').read_text(encoding='utf-8')
tree = ast.parse(source)
nodes = {n.name:n for n in tree.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}
definitions = [
 ('식재료 등록','create_ingredient','SC-01','이름, 단위, 부족 기준'),
 ('입고 처리','receipt','SC-01','재료, 양, 기한, 보관 위치'),
 ('FIFO·FEFO 출고','create_usage','SC-01, SC-02','재료, 수량, 기준, 요청 키'),
 ('출고 취소','cancel_usage','SC-04','출고 ID'),
 ('재고 실사','count_lot','SC-03','로트, 이전 수량, 실제 수량, 사유'),
 ('유통기한 임박 조회','alerts','SC-01','조회 시점'),
 ('재고 변동 조회','report_movements','SC-04','기간, 재료, 유형, 정렬, 페이지'),
 ('재료별 집계','report_movements','SC-04','기간, 재료, 유형'),
 ('단위 변경','change_ingredient_unit','SC-04','재료, 단위, 버전'),
 ('출고 이력','list_usages','SC-04','조회'),
 ('냉장고 현황','storage','SC-01','조회'),
 ('입고 로트 조회','lots','SC-01','식재료 ID'),
 ('실사 이력','adjustment_history','SC-03','조회'),
 ('로트 수정','update_lot','SC-01','로트, 기한, 위치'),
 ('보관 위치 추가','create_storage_location','SC-01','위치 이름'),
 ('보관 위치 삭제','delete_storage_location','SC-01','위치 ID'),
 ('재고 현황','ingredients','SC-01','조회'),
 ('재고 변동 이력','movements','SC-04','식재료 ID'),
 ('보관 로트 조회','storage_lots','SC-01','조회'),
 ('AI 검색과 질문','interpret_search','SC-04','검색어'),
]
wb=Workbook(); wb.remove(wb.active)
headers={
 'Requirement':['요구사항 ID','구분','요구사항명','상세 설명','우선순위','관련 시나리오','비고'],
 'Feature':['기능 ID','기능명','상세 설명','구분','관련 요구사항 ID','입력','출력','담당자','비고'],
 'Function':['함수 ID','함수명','함수 원형 (signature)','설명','관련 기능 ID','사용 질의 ID','반환값 · 오류 처리','소스 파일','비고'],
 'Query':['질의 ID','질의명','유형','SQL 문','관련 함수 ID','사용 테이블','트랜잭션 · 잠금','인덱스 · 성능','비고'],
 'Test':['테스트 ID','관련 요구사항 ID','테스트 상황','실행 방법 (명령·절차)','기대 결과','실제 결과','통과 여부','비고']}
for name, header in headers.items():
 s=wb.create_sheet(name);s.append([name+' 명세']);s.append(header);s.append([]);s.freeze_panes='B4'
 s.row_dimensions[2].height=28
 for cell in s[2]:cell.font=Font(bold=True,color='FFFFFF');cell.fill=PatternFill('solid',fgColor='235840');cell.alignment=Alignment(wrap_text=True,vertical='center')
 for i in range(1,len(header)+1):s.column_dimensions[get_column_letter(i)].width=24
 s.column_dimensions['A'].width=15
 if name=='Query':s.column_dimensions['D'].width=95

known=['ingredients','inventory_lots','storage_locations','stock_usages','usage_lot_allocations','stock_movements','stock_adjustments','ingredient_unit_changes','pickup_slots','reservations','reservation_lot_allocations']
qnumber=0
for num,(label,fn,scenario,inputs) in enumerate(definitions,1):
 req=f'REQ-{num:02}'; feat=f'FEAT-{num:02}'; func=f'FUNC-{num:02}'
 wb['Requirement'].append([req,'기능',label,label+' 기능 제공','필수',scenario,''])
 wb['Feature'].append([feat,label,label,'핵심',req,inputs,'처리 결과 또는 오류','이민성',''])
 statements=[]
 def collect(name,seen):
  if name in seen:return
  seen.add(name)
  for n in ast.walk(nodes[name]):
   if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=='execute' and n.args and isinstance(n.args[0],ast.Constant) and isinstance(n.args[0].value,str):
    statements.append(n.args[0].value.strip())
   if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id in ('dispose_expired','lock_ingredient_with_unit','storage_lots'):
    collect(n.func.id,seen)
 collect(fn,set())
 if fn=='report_movements':
  statements=["SELECT count(*) AS n FROM stock_movements m WHERE m.created_at >= %s AND m.created_at < %s",
   "SELECT m.id,m.created_at,m.ingredient_id,i.name,m.lot_id,m.delta,m.reason,m.unit_snapshot AS unit FROM stock_movements m JOIN ingredients i ON i.id=m.ingredient_id WHERE m.created_at >= %s AND m.created_at < %s ORDER BY m.created_at DESC,m.id DESC LIMIT %s OFFSET %s",
   "SELECT m.ingredient_id,i.name,m.unit_snapshot AS unit,m.reason,count(*) AS count,sum(m.delta) AS amount FROM stock_movements m JOIN ingredients i ON i.id=m.ingredient_id WHERE m.created_at >= %s AND m.created_at < %s GROUP BY m.ingredient_id,i.name,m.unit_snapshot,m.reason ORDER BY i.name,m.unit_snapshot,m.reason"]
 ids=[]
 for sql in statements:
  qnumber+=1;qid=f'QRY-{qnumber:03}';ids.append(qid)
  tables=', '.join(t for t in known if re.search(r'\b'+t+r'\b',sql,re.I)) or '없음'
  wb['Query'].append([qid,fn,sql.split()[0],sql,func,tables,'FOR UPDATE' if 'FOR UPDATE' in sql else '연결 컨텍스트','미측정','report 조건은 기본 분기' if fn=='report_movements' else '직접 실행 질의'])
 wb['Function'].append([func,fn,fn+'(...)',label,feat,', '.join(ids) if ids else '없음', '결과 또는 HTTP 오류','backend/fresh_main.py','보조 함수 질의 포함; 보고서 질의는 기본 조건'])

tests=[('REQ-03','동시 출고','test_concurrent_and_cancel','성공 1건, 실패 1건','201 1건과 409 1건, 취소 후 200g'),('REQ-03','오류 롤백','test_retry_and_error_rollback','오류 직전 재고 유지','강제 오류 후 190g 유지'),('REQ-03','FIFO·FEFO','test_fifo_fefo','정책 순서별 로트 차감','각 정책별 로트 선택 확인'),('REQ-05','실사 롤백','test_count_rolls_back_if_movement_fails','수량과 이력 롤백','로트 100g, 총 200g, 조정 0건'),('REQ-07','검색과 집계','test_reports_filter_pagination_and_unit_separation','2건 페이지와 합계','2건, 합계 -30g'),('REQ-09','단위 변경','test_unit_change_keeps_numbers_and_preserves_history_units','과거 이력 단위 보존','과거 g 이력 유지')]
for n,(req,name,method,expected,actual) in enumerate(tests,1):wb['Test'].append([f'TEST-{n:02}',req,name,method,expected,actual,'통과','2026-12-13 격리 테스트 DB'])
for s in wb:
 for row in s.iter_rows(min_row=4):
  longest=max((len(str(cell.value or ''))/(90 if s.title=='Query' and cell.column==4 else 24) for cell in row),default=1)
  s.row_dimensions[row[0].row].height=min(400,max(42,16*(int(longest)+2)))
  for cell in row:cell.alignment=Alignment(vertical='top',wrap_text=True)
wb.save(root/'docs/FreshStock_spec.xlsx')
print('saved',qnumber,'queries')
