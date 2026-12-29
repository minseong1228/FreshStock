-- 기존 운영 DB를 2026-12 피드백 반영 구조(sql/schema.sql)로 바꾸는 마이그레이션.
-- 새 DB에는 실행하지 마세요. 새 DB는 sql/schema.sql 만 실행하면 됩니다.
-- 반드시 백업 후 한 번 실행합니다. 하나라도 실패하면 전체가 롤백됩니다.
--
-- 바뀌는 것
--  1. 화면이 없어진 예약 테이블 3개(pickup_slots, reservations, reservation_lot_allocations) 삭제
--  2. 재고를 사용자별로 분리: 기존 재고는 가장 먼저 만든 관리자 계정(없으면 첫 계정)의 소유로 옮김
--  3. 보관 위치를 이름(text) 대신 storage_locations FK로 참조
--  4. 입고·출고·취소·실사·단위 변경·변동 이력에 처리한 사용자 열 추가 (기존 행은 위 소유자로 채움)
--  5. 입고에도 request_key/request_hash 추가 (기존 로트는 무작위 키)
--  6. 총재고 = 로트 잔량 합계를 지연 제약 트리거로 강제
BEGIN;

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM app_users) THEN
    RAISE EXCEPTION '계정이 없습니다. 기존 재고를 넘겨받을 관리자 계정을 먼저 만드세요.';
  END IF;
  -- 취소된 예약은 재고에 영향이 없으므로 정리한다. 진행 중인 예약이 있으면 재고가 묶여 있으므로 중단한다.
  IF to_regclass('public.reservations') IS NOT NULL AND EXISTS (SELECT 1 FROM reservations WHERE status <> 'CANCELLED') THEN
    RAISE EXCEPTION '취소되지 않은 예약이 남아 있습니다. 백업한 뒤 예약을 취소하고 다시 실행하세요.';
  END IF;
  -- 예약·예약 취소 변동(RESERVE, RESERVE_CANCEL)은 로트마다 합계가 0일 때만 지운다.
  IF EXISTS (SELECT 1 FROM stock_movements WHERE reason IN ('RESERVE','RESERVE_CANCEL')
             GROUP BY ingredient_id, lot_id HAVING SUM(delta) <> 0) THEN
    RAISE EXCEPTION '예약 변동 이력의 합계가 0이 아닌 로트가 있습니다. 확인 후 다시 실행하세요.';
  END IF;
  IF EXISTS (SELECT 1 FROM ingredients i
             WHERE i.stock <> COALESCE((SELECT SUM(remaining) FROM inventory_lots l WHERE l.ingredient_id=i.id),0)) THEN
    RAISE EXCEPTION '총재고와 로트 합계가 다른 재료가 있습니다. /api/reports/stock-consistency 로 확인 후 바로잡으세요.';
  END IF;
END $$;

CREATE TEMP TABLE migration_owner ON COMMIT DROP AS
SELECT id FROM app_users ORDER BY (role='admin') DESC, id LIMIT 1;

-- 1) 예약 기능 제거 (취소된 예약과 합계 0인 예약 변동 이력만 남아 있음을 위에서 확인했다)
DELETE FROM stock_movements WHERE reason IN ('RESERVE','RESERVE_CANCEL');
ALTER TABLE stock_movements DROP COLUMN IF EXISTS reservation_id;
DROP TABLE IF EXISTS reservation_lot_allocations;
DROP TABLE IF EXISTS reservations;
DROP TABLE IF EXISTS pickup_slots;

-- 2) 식재료 소유자
ALTER TABLE ingredients ADD COLUMN owner_id bigint REFERENCES app_users(id);
UPDATE ingredients SET owner_id=(SELECT id FROM migration_owner);
ALTER TABLE ingredients ALTER COLUMN owner_id SET NOT NULL;
ALTER TABLE ingredients DROP CONSTRAINT ingredients_name_key;
ALTER TABLE ingredients ADD CONSTRAINT ingredients_owner_id_name_key UNIQUE (owner_id, name);
ALTER TABLE ingredients ADD CONSTRAINT ingredients_id_owner_id_key UNIQUE (id, owner_id);

-- 3) 보관 위치 소유자. 로트가 쓰던 위치 이름 중 목록에 없는 것도 등록한다.
ALTER TABLE storage_locations ADD COLUMN owner_id bigint REFERENCES app_users(id);
UPDATE storage_locations SET owner_id=(SELECT id FROM migration_owner);
INSERT INTO storage_locations(owner_id,name)
SELECT DISTINCT (SELECT id FROM migration_owner), l.location FROM inventory_lots l
WHERE NOT EXISTS (SELECT 1 FROM storage_locations s WHERE s.name=l.location);
ALTER TABLE storage_locations ALTER COLUMN owner_id SET NOT NULL;
ALTER TABLE storage_locations DROP CONSTRAINT storage_locations_name_key;
ALTER TABLE storage_locations ADD CONSTRAINT storage_locations_owner_id_name_key UNIQUE (owner_id, name);
ALTER TABLE storage_locations ADD CONSTRAINT storage_locations_id_owner_id_key UNIQUE (id, owner_id);
-- 다른 계정은 빈 재고와 기본 보관 위치로 시작한다.
INSERT INTO storage_locations(owner_id,name)
SELECT u.id, d.name FROM app_users u CROSS JOIN (VALUES (1,'1층'),(2,'2층'),(3,'3층'),(4,'야채칸')) AS d(ord,name)
WHERE u.id <> (SELECT id FROM migration_owner) ORDER BY u.id, d.ord;

-- 4) 입고 로트: 소유자, 보관 위치 FK, 입고자, 요청 키
ALTER TABLE inventory_lots
  ADD COLUMN owner_id bigint, ADD COLUMN location_id bigint,
  ADD COLUMN received_by bigint REFERENCES app_users(id),
  ADD COLUMN request_key uuid, ADD COLUMN request_hash text;
UPDATE inventory_lots l SET owner_id=i.owner_id, received_by=i.owner_id,
       location_id=(SELECT s.id FROM storage_locations s WHERE s.owner_id=i.owner_id AND s.name=l.location),
       request_key=gen_random_uuid(), request_hash='migrated'
FROM ingredients i WHERE i.id=l.ingredient_id;
ALTER TABLE inventory_lots
  ALTER COLUMN owner_id SET NOT NULL, ALTER COLUMN location_id SET NOT NULL, ALTER COLUMN received_by SET NOT NULL,
  ALTER COLUMN request_key SET NOT NULL, ALTER COLUMN request_hash SET NOT NULL,
  ADD CONSTRAINT inventory_lots_request_key_key UNIQUE (request_key),
  DROP CONSTRAINT inventory_lots_ingredient_id_fkey,
  ADD CONSTRAINT inventory_lots_ingredient_owner_fkey FOREIGN KEY (ingredient_id, owner_id) REFERENCES ingredients(id, owner_id),
  ADD CONSTRAINT inventory_lots_location_owner_fkey FOREIGN KEY (location_id, owner_id) REFERENCES storage_locations(id, owner_id),
  DROP COLUMN location;

-- 5) 출고: 처리자와 취소자
ALTER TABLE stock_usages ADD COLUMN used_by bigint REFERENCES app_users(id), ADD COLUMN cancelled_by bigint REFERENCES app_users(id);
UPDATE stock_usages u SET used_by=i.owner_id, cancelled_by=CASE WHEN u.status='CANCELLED' THEN i.owner_id END
FROM ingredients i WHERE i.id=u.ingredient_id;
ALTER TABLE stock_usages ALTER COLUMN used_by SET NOT NULL,
  ADD CONSTRAINT stock_usages_cancelled_by_check CHECK ((status='CANCELLED') = (cancelled_by IS NOT NULL));

-- 6) 실사·단위 변경: 처리자
ALTER TABLE stock_adjustments ADD COLUMN adjusted_by bigint REFERENCES app_users(id);
UPDATE stock_adjustments a SET adjusted_by=i.owner_id FROM ingredients i WHERE i.id=a.ingredient_id;
ALTER TABLE stock_adjustments ALTER COLUMN adjusted_by SET NOT NULL;
ALTER TABLE ingredient_unit_changes ADD COLUMN changed_by bigint REFERENCES app_users(id);
UPDATE ingredient_unit_changes c SET changed_by=i.owner_id FROM ingredients i WHERE i.id=c.ingredient_id;
ALTER TABLE ingredient_unit_changes ALTER COLUMN changed_by SET NOT NULL;

-- 7) 변동 이력: 처리자(자동 폐기는 NULL), 예약 사유 제거
ALTER TABLE stock_movements ADD COLUMN actor_id bigint REFERENCES app_users(id);
UPDATE stock_movements m SET actor_id=i.owner_id FROM ingredients i WHERE i.id=m.ingredient_id AND m.reason<>'DISPOSE';
ALTER TABLE stock_movements DROP CONSTRAINT stock_movements_reason_check;
ALTER TABLE stock_movements
  ADD CONSTRAINT stock_movements_reason_check CHECK (reason IN ('RECEIPT','DISPOSE','USE','USE_CANCEL','ADJUSTMENT')),
  ADD CONSTRAINT stock_movements_actor_check CHECK (reason = 'DISPOSE' OR actor_id IS NOT NULL);

-- 8) 인덱스
DROP INDEX IF EXISTS idx_inventory_lots_expiry;
CREATE INDEX idx_ingredients_owner       ON ingredients(owner_id, id) WHERE archived_at IS NULL;
CREATE INDEX idx_inventory_lots_expiry   ON inventory_lots(owner_id, expires_on) WHERE remaining > 0;
CREATE INDEX idx_inventory_lots_location ON inventory_lots(location_id) WHERE remaining > 0;
CREATE INDEX idx_stock_usages_ingredient ON stock_usages(ingredient_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_movements_created_id ON stock_movements(created_at DESC, id DESC);

-- 9) 총재고 = 로트 잔량 합계 강제 (schema.sql 과 같은 정의)
CREATE FUNCTION check_stock_matches_lots() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  target bigint;
  stored numeric;
  lot_sum numeric;
BEGIN
  -- NEW의 열은 테이블마다 다르므로 CASE 대신 IF로 나눈다(CASE는 두 분기를 모두 해석한다).
  IF TG_TABLE_NAME = 'ingredients' THEN
    target := NEW.id;
  ELSE
    target := NEW.ingredient_id;
  END IF;
  SELECT stock INTO stored FROM ingredients WHERE id = target;
  SELECT COALESCE(SUM(remaining), 0) INTO lot_sum FROM inventory_lots WHERE ingredient_id = target;
  IF stored IS DISTINCT FROM lot_sum THEN
    RAISE EXCEPTION '총재고(%)와 로트 잔량 합계(%)가 다릅니다. 재료 ID %', stored, lot_sum, target
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN NULL;
END;
$$;
CREATE CONSTRAINT TRIGGER ingredients_stock_matches_lots
  AFTER INSERT OR UPDATE OF stock ON ingredients
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_stock_matches_lots();
CREATE CONSTRAINT TRIGGER lots_stock_matches_ingredient
  AFTER INSERT OR UPDATE OF remaining, ingredient_id ON inventory_lots
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_stock_matches_lots();

ALTER TABLE ingredients           ENABLE ROW LEVEL SECURITY;
ALTER TABLE inventory_lots        ENABLE ROW LEVEL SECURITY;
ALTER TABLE stock_usages          ENABLE ROW LEVEL SECURITY;
ALTER TABLE usage_lot_allocations ENABLE ROW LEVEL SECURITY;
ALTER TABLE stock_movements       ENABLE ROW LEVEL SECURITY;

COMMIT;
