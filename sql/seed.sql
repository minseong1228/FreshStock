-- FreshStock 시연용 초기 데이터 (가상 데이터)
-- docker compose의 빈 DB 초기화 시 schema.sql 다음에 자동 실행됩니다.
-- 날짜는 실행 시각(Asia/Seoul) 기준 상대값이므로 언제 실행해도
-- 임박·당일 만료·만료·부족 재고 상태가 함께 나타납니다.
-- 재고는 계정마다 따로 관리하므로 두 시연 계정에 서로 다른 재고를 넣습니다.
--   demo_staff (재고 담당자, 직원) : 식당 A의 재고 8종
--   demo_owner (관리자, 사장)      : 식당 B의 재고 3종
--   두 계정의 비밀번호: freshstock-demo-2026  (로컬 시연 전용. 운영 DB에는 실행하지 마세요)
BEGIN;

-- 0) 시연 계정과 기본 보관 위치
INSERT INTO app_users(username,password_hash,role) VALUES
 ('demo_staff','pbkdf2_sha256$600000$5224fdabd8fe27918464aec9088d05c8$18705e16d4d0147db428486b9cb1f05e07bcf0c612b3da16f9702b33f5206fed','staff'),
 ('demo_owner','pbkdf2_sha256$600000$ef18822982ec5119471300244a078dc6$5e1e9687112bef63a629c463b5dbb14d7430264260daf7f87248821c2ccafa55','admin');

INSERT INTO storage_locations(owner_id,name)
SELECT u.id, loc.name FROM app_users u
CROSS JOIN (VALUES (1,'1층'),(2,'2층'),(3,'3층'),(4,'야채칸')) AS loc(ord,name)
WHERE u.username IN ('demo_staff','demo_owner')
ORDER BY u.id, loc.ord;

-- 1) 식재료: 총 재고(stock)는 마지막에 로트 잔량 합계로 맞춥니다.
INSERT INTO ingredients(owner_id,name,unit,threshold)
SELECT u.id, v.name, v.unit, v.threshold
FROM (VALUES
 ('demo_staff','상추','g',500),
 ('demo_staff','양파','g',1000),
 ('demo_staff','닭가슴살','g',2000),
 ('demo_staff','우유','ml',1000),
 ('demo_staff','계란','개',30),
 ('demo_staff','두부','모',5),
 ('demo_staff','대파','g',300),
 ('demo_staff','토마토','g',500),
 ('demo_owner','쌀','kg',10),
 ('demo_owner','김치','kg',5),
 ('demo_owner','상추','g',300)
) AS v(username,name,unit,threshold)
JOIN app_users u ON u.username=v.username;

-- 2) 입고 로트: (계정, 재료, 입고 n일 전, 유통기한 오늘+n일, 위치, 수량)
INSERT INTO inventory_lots(ingredient_id,owner_id,location_id,received_at,received_by,expires_on,initial_amount,remaining,request_key,request_hash)
SELECT i.id, u.id, s.id, now()-make_interval(days=>v.recv_ago), u.id,
       (now() AT TIME ZONE 'Asia/Seoul')::date+v.exp_in, v.amount, v.amount, gen_random_uuid(), 'seed'
FROM (VALUES
 ('demo_staff','상추',6,1,'야채칸',800),
 ('demo_staff','상추',2,5,'야채칸',1000),
 ('demo_staff','양파',10,30,'3층',3000),
 ('demo_staff','닭가슴살',4,2,'1층',2000),
 ('demo_staff','닭가슴살',1,6,'1층',3000),
 ('demo_staff','우유',5,0,'2층',1000),      -- 오늘 만료 (TODAY 알림)
 ('demo_staff','우유',1,7,'2층',2000),
 ('demo_staff','계란',7,14,'2층',60),
 ('demo_staff','두부',3,3,'2층',6),
 ('demo_staff','대파',9,-1,'야채칸',400),   -- 이미 만료: 화면을 열면 서버가 자동 폐기(DISPOSE)
 ('demo_staff','대파',2,6,'야채칸',300),    -- 부족 기준(300) 이하 → 부족 재고 표시
 ('demo_staff','토마토',3,4,'야채칸',600),
 ('demo_owner','쌀',5,180,'3층',40),
 ('demo_owner','김치',4,20,'1층',12),
 ('demo_owner','상추',1,3,'야채칸',200)    -- 같은 이름이지만 demo_staff의 상추와 별개 재고
) AS v(username,name,recv_ago,exp_in,loc,amount)
JOIN app_users u ON u.username=v.username
JOIN ingredients i ON i.owner_id=u.id AND i.name=v.name
JOIN storage_locations s ON s.owner_id=u.id AND s.name=v.loc
ORDER BY v.recv_ago DESC;

-- 3) 입고 변동 이력
INSERT INTO stock_movements(ingredient_id,lot_id,delta,reason,actor_id,created_at)
SELECT ingredient_id,id,initial_amount,'RECEIPT',received_by,received_at FROM inventory_lots ORDER BY id;

-- 4) 출고 이력: 실제 API와 같은 규칙(FIFO/FEFO, 유효 로트만)으로 로트에 배정
DO $$
DECLARE
 today date := (now() AT TIME ZONE 'Asia/Seoul')::date;
 u record; l record;
 actor bigint; ing bigint; uid bigint; need numeric; take numeric; at timestamptz;
BEGIN
 FOR u IN SELECT * FROM (VALUES
   ('demo_staff','양파',1200::numeric,'FIFO',5,false),
   ('demo_staff','상추',300::numeric,'FIFO',3,false),
   ('demo_staff','계란',36::numeric,'FIFO',2,false),
   ('demo_staff','닭가슴살',1500::numeric,'FEFO',1,false),
   ('demo_staff','두부',2::numeric,'FIFO',1,false),
   ('demo_staff','우유',300::numeric,'FIFO',1,true),   -- 취소된 출고 (USE 후 USE_CANCEL)
   ('demo_staff','토마토',200::numeric,'FEFO',0,false),
   ('demo_owner','쌀',8::numeric,'FIFO',2,false),
   ('demo_owner','김치',3::numeric,'FIFO',1,false)
 ) AS v(username,name,amount,policy,days_ago,cancelled)
 LOOP
  SELECT id INTO actor FROM app_users WHERE username=u.username;
  SELECT id INTO ing FROM ingredients WHERE owner_id=actor AND name=u.name;
  at := now()-make_interval(days=>u.days_ago)-interval '2 hours';
  INSERT INTO stock_usages(ingredient_id,amount,policy,request_key,request_hash,note,status,used_by,created_at,cancelled_by,cancelled_at)
  VALUES (ing,u.amount,u.policy,gen_random_uuid(),'seed','시연용 초기 데이터',
          CASE WHEN u.cancelled THEN 'CANCELLED' ELSE 'CONFIRMED' END, actor, at,
          CASE WHEN u.cancelled THEN actor END,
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
   INSERT INTO stock_movements(ingredient_id,lot_id,usage_id,delta,reason,actor_id,created_at) VALUES (ing,l.id,uid,-take,'USE',actor,at);
   IF u.cancelled THEN
    INSERT INTO stock_movements(ingredient_id,lot_id,usage_id,delta,reason,actor_id,created_at) VALUES (ing,l.id,uid,take,'USE_CANCEL',actor,at+interval '1 hour');
   ELSE
    UPDATE inventory_lots SET remaining=remaining-take WHERE id=l.id;
   END IF;
   need := need-take;
  END LOOP;
  IF need>0 THEN RAISE EXCEPTION '시드 출고 재고 부족: % %', u.username, u.name; END IF;
 END LOOP;
END $$;

-- 5) 재고 실사 이력: demo_staff 계란 2개 파손
WITH lot AS (
 SELECT l.id,l.ingredient_id,l.remaining,l.owner_id FROM inventory_lots l
 JOIN ingredients i ON i.id=l.ingredient_id JOIN app_users u ON u.id=i.owner_id
 WHERE i.name='계란' AND u.username='demo_staff'
), adj AS (
 INSERT INTO stock_adjustments(ingredient_id,lot_id,before_amount,after_amount,reason,request_key,request_hash,adjusted_by,created_at)
 SELECT ingredient_id,id,remaining,remaining-2,'운반 중 파손',gen_random_uuid(),'seed',owner_id,now()-interval '1 day' FROM lot
 RETURNING ingredient_id,lot_id,before_amount,after_amount,adjusted_by,created_at
), mv AS (
 INSERT INTO stock_movements(ingredient_id,lot_id,delta,reason,actor_id,created_at)
 SELECT ingredient_id,lot_id,after_amount-before_amount,'ADJUSTMENT',adjusted_by,created_at FROM adj
)
UPDATE inventory_lots SET remaining=remaining-2 WHERE id=(SELECT id FROM lot);

-- 6) 총 재고 = 로트 잔량 합계. COMMIT 때 지연 제약 트리거가 일치 여부를 검사합니다.
UPDATE ingredients i SET stock=COALESCE((SELECT SUM(remaining) FROM inventory_lots l WHERE l.ingredient_id=i.id),0);

COMMIT;
