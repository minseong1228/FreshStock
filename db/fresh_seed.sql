-- FreshStock 시연용 초기 데이터 (가상 데이터)
-- docker compose의 빈 DB 초기화 시 fresh_schema.sql 다음에 자동 실행됩니다.
-- 날짜는 실행 시각(Asia/Seoul) 기준 상대값이므로 언제 실행해도
-- 임박·당일 만료·만료·부족 재고 상태가 함께 나타납니다.
-- 보관 위치(1층, 2층, 3층, 야채칸)는 fresh_schema.sql에서 생성합니다.
-- 운영 DB에는 실행하지 마세요. (재료명 UNIQUE로 두 번 실행하면 실패합니다)
BEGIN;

-- 1) 식재료: 총 재고(stock)는 마지막에 로트 잔량 합계로 맞춥니다.
INSERT INTO ingredients(name,unit,threshold) VALUES
 ('상추','g',500),
 ('양파','g',1000),
 ('닭가슴살','g',2000),
 ('우유','ml',1000),
 ('계란','개',30),
 ('두부','모',5),
 ('대파','g',300),
 ('토마토','g',500);

-- 2) 입고 로트: (재료, 입고 n일 전, 유통기한 오늘+n일, 위치, 수량)
INSERT INTO inventory_lots(ingredient_id,received_at,expires_on,location,initial_amount,remaining)
SELECT i.id, now()-make_interval(days=>v.recv_ago), (now() AT TIME ZONE 'Asia/Seoul')::date+v.exp_in, v.loc, v.amount, v.amount
FROM (VALUES
 ('상추',6,1,'야채칸',800),
 ('상추',2,5,'야채칸',1000),
 ('양파',10,30,'3층',3000),
 ('닭가슴살',4,2,'1층',2000),
 ('닭가슴살',1,6,'1층',3000),
 ('우유',5,0,'2층',1000),      -- 오늘 만료 (TODAY 알림)
 ('우유',1,7,'2층',2000),
 ('계란',7,14,'2층',60),
 ('두부',3,3,'2층',6),
 ('대파',9,-1,'야채칸',400),   -- 이미 만료: 화면을 열면 서버가 자동 폐기(DISPOSE)
 ('대파',2,6,'야채칸',300),    -- 부족 기준(300) 이하 → 부족 재고 표시
 ('토마토',3,4,'야채칸',600)
) AS v(name,recv_ago,exp_in,loc,amount)
JOIN ingredients i ON i.name=v.name
ORDER BY v.recv_ago DESC;

-- 3) 입고 변동 이력
INSERT INTO stock_movements(ingredient_id,lot_id,delta,reason,created_at)
SELECT ingredient_id,id,initial_amount,'RECEIPT',received_at FROM inventory_lots ORDER BY id;

-- 4) 출고 이력: 실제 API와 같은 규칙(FIFO/FEFO, 유효 로트만)으로 로트에 배정
DO $$
DECLARE
 today date := (now() AT TIME ZONE 'Asia/Seoul')::date;
 u record; l record;
 ing bigint; uid bigint; need numeric; take numeric; at timestamptz;
BEGIN
 FOR u IN SELECT * FROM (VALUES
   ('양파',1200::numeric,'FIFO',5,false),
   ('상추',300::numeric,'FIFO',3,false),
   ('계란',36::numeric,'FIFO',2,false),
   ('닭가슴살',1500::numeric,'FEFO',1,false),
   ('두부',2::numeric,'FIFO',1,false),
   ('우유',300::numeric,'FIFO',1,true),   -- 취소된 출고 (USE 후 USE_CANCEL)
   ('토마토',200::numeric,'FEFO',0,false)
 ) AS v(name,amount,policy,days_ago,cancelled)
 LOOP
  SELECT id INTO ing FROM ingredients WHERE name=u.name;
  at := now()-make_interval(days=>u.days_ago)-interval '2 hours';
  INSERT INTO stock_usages(ingredient_id,amount,policy,request_key,request_hash,note,status,created_at,cancelled_at)
  VALUES (ing,u.amount,u.policy,gen_random_uuid(),'seed','시연용 초기 데이터',
          CASE WHEN u.cancelled THEN 'CANCELLED' ELSE 'CONFIRMED' END, at,
          CASE WHEN u.cancelled THEN at+interval '1 hour' END)
  RETURNING id INTO uid;
  need := u.amount;
  FOR l IN SELECT id,remaining FROM inventory_lots
           WHERE ingredient_id=ing AND remaining>0 AND expires_on>=today AND received_at<=at
           ORDER BY CASE WHEN u.policy='FEFO' THEN expires_on END, received_at, id
  LOOP
   EXIT WHEN need<=0;
   take := LEAST(need,l.remaining);
   INSERT INTO usage_lot_allocations(usage_id,lot_id,amount) VALUES (uid,l.id,take);
   INSERT INTO stock_movements(ingredient_id,lot_id,usage_id,delta,reason,created_at) VALUES (ing,l.id,uid,-take,'USE',at);
   IF u.cancelled THEN
    INSERT INTO stock_movements(ingredient_id,lot_id,usage_id,delta,reason,created_at) VALUES (ing,l.id,uid,take,'USE_CANCEL',at+interval '1 hour');
   ELSE
    UPDATE inventory_lots SET remaining=remaining-take WHERE id=l.id;
   END IF;
   need := need-take;
  END LOOP;
  IF need>0 THEN RAISE EXCEPTION '시드 출고 재고 부족: %', u.name; END IF;
 END LOOP;
END $$;

-- 5) 재고 실사 이력: 계란 2개 파손
WITH lot AS (
 SELECT l.id,l.ingredient_id,l.remaining FROM inventory_lots l JOIN ingredients i ON i.id=l.ingredient_id WHERE i.name='계란'
), adj AS (
 INSERT INTO stock_adjustments(ingredient_id,lot_id,before_amount,after_amount,reason,request_key,request_hash,created_at)
 SELECT ingredient_id,id,remaining,remaining-2,'운반 중 파손',gen_random_uuid(),'seed',now()-interval '1 day' FROM lot
 RETURNING ingredient_id,lot_id,before_amount,after_amount,created_at
), mv AS (
 INSERT INTO stock_movements(ingredient_id,lot_id,delta,reason,created_at)
 SELECT ingredient_id,lot_id,after_amount-before_amount,'ADJUSTMENT',created_at FROM adj
)
UPDATE inventory_lots SET remaining=remaining-2 WHERE id=(SELECT id FROM lot);

-- 6) 총 재고 = 로트 잔량 합계 (정합성 검사에서 불일치 0건)
UPDATE ingredients i SET stock=COALESCE((SELECT SUM(remaining) FROM inventory_lots l WHERE l.ingredient_id=i.id),0);

COMMIT;
