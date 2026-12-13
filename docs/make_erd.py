from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A3, landscape
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from pathlib import Path

pdfmetrics.registerFont(TTFont('Malgun', r'C:\Windows\Fonts\malgun.ttf'))
out = Path(__file__).parent / 'FreshStock_erd.pdf'
c = canvas.Canvas(str(out), pagesize=landscape(A3))
w, h = landscape(A3)

def title(text, note):
    c.setFont('Malgun', 17); c.drawString(28, h-32, text)
    c.setFont('Malgun', 9); c.drawString(28, h-50, note)

def box(x,y,width,title,lines):
    height = 25 + 13*len(lines)
    c.setFillColorRGB(.95,.97,.95); c.rect(x,y-height,width,height,fill=1,stroke=1)
    c.setFillColorRGB(.09,.25,.19); c.rect(x,y-22,width,22,fill=1,stroke=0)
    c.setFillColorRGB(1,1,1); c.setFont('Malgun',10); c.drawString(x+6,y-16,title)
    c.setFillColorRGB(0,0,0); c.setFont('Malgun',8)
    for i,line in enumerate(lines): c.drawString(x+6,y-36-13*i,line)

title('FreshStock ERD - 현재 스키마 (핵심)', 'PK: 기본키 / FK: 외래키. 관계는 하단에 명시. 보관 위치는 문자열이며 FK가 아님.')
c.setStrokeColorRGB(.35,.45,.38); c.setLineWidth(1)
# Connect the core parent-child relationships. Other optional references are listed below.
for x1,y1,x2,y2 in [(273,h-105,310,h-105),(273,h-120,290,h-120),(290,h-120,290,h-240),(290,h-240,310,h-240),(560,h-110,600,h-110),(435,h-300,435,h-390)]:
    c.line(x1,y1,x2,y2)
c.setFont('Malgun',8); c.drawString(278,h-100,'1'); c.drawString(301,h-100,'N'); c.drawString(442,h-375,'N')
boxes=[
 (28,h-70,245,'ingredients',['PK id','name UNIQUE, unit','stock, threshold, unit_revision']),
 (28,h-180,245,'storage_locations',['PK id','name UNIQUE']),
 (28,h-260,245,'ingredient_unit_changes',['PK id','FK ingredient_id → ingredients.id','old_unit, new_unit','old_stock, new_stock, changed_at']),
 (310,h-70,250,'inventory_lots',['PK id','FK ingredient_id → ingredients.id','received_at, expires_on, location','initial_amount, remaining']),
 (310,h-210,250,'stock_usages',['PK id','FK ingredient_id → ingredients.id','amount, policy, request_key UNIQUE','request_hash, note, status','created_at, cancelled_at, unit_snapshot']),
 (310,h-390,250,'usage_lot_allocations',['PK/FK usage_id → stock_usages.id','PK/FK lot_id → inventory_lots.id','amount']),
 (600,h-70,250,'stock_movements',['PK id','FK ingredient_id → ingredients.id','FK lot_id → inventory_lots.id (NULL)','FK usage_id → stock_usages.id (NULL)','FK reservation_id → reservations.id (NULL)','delta, reason, created_at, unit_snapshot']),
 (600,h-270,250,'stock_adjustments',['PK id','FK ingredient_id → ingredients.id','FK lot_id → inventory_lots.id','before_amount, after_amount, reason','request_key UNIQUE, request_hash','created_at, unit_snapshot'])]
for args in boxes: box(*args)
c.setFont('Malgun',9)
for i,line in enumerate(['관계: ingredients 1 : N inventory_lots / stock_usages / stock_movements / stock_adjustments / ingredient_unit_changes',
 'stock_usages 1 : N usage_lot_allocations N : 1 inventory_lots; inventory_lots 1 : N stock_adjustments',
 'stock_movements의 lot, usage, reservation 참조는 선택적이며 그 외 FK는 필수다.']): c.drawString(28,100-16*i,line)
c.showPage()
title('FreshStock ERD - 호환용 예약 테이블', '예약 화면은 제거됨. 이 테이블과 관련 API는 현재 스키마에 남아 있음.')
c.setStrokeColorRGB(.35,.45,.38); c.line(283,h-120,325,h-120); c.line(595,h-120,635,h-120)
c.setFont('Malgun',8); c.drawString(288,h-115,'1'); c.drawString(315,h-115,'N'); c.drawString(600,h-115,'1'); c.drawString(625,h-115,'N')
box(28,h-80,255,'pickup_slots',['PK id','starts_at UNIQUE, ends_at','capacity, reserved'])
box(325,h-80,270,'reservations',['PK id','FK slot_id → pickup_slots.id','FK ingredient_id → ingredients.id','amount, policy, note','request_key UNIQUE, request_hash','status, created_at, cancelled_at','unit_snapshot'])
box(635,h-80,290,'reservation_lot_allocations',['PK/FK reservation_id → reservations.id','PK/FK lot_id → inventory_lots.id','amount'])
c.setFont('Malgun',10)
c.drawString(28,h-300,'pickup_slots 1 : N reservations; ingredients 1 : N reservations')
c.drawString(28,h-320,'reservations 1 : N reservation_lot_allocations N : 1 inventory_lots')
c.drawString(28,h-340,'reservations 1 : N stock_movements (선택적 참조)')
c.save()
print(out)
