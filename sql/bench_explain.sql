-- FreshStock 인덱스 실행 계획 비교 스크립트 (시연·검증용)
-- 사용법 (로컬 Docker):
--   docker compose cp sql/bench_explain.sql db:/tmp/bench_explain.sql
--   docker compose exec db psql -U freshstock -d freshstock -P pager=off -f /tmp/bench_explain.sql
-- 하는 일:
--   1) 시험용 계정 1개, 재료 50개, 입고 로트 30,000건, 재고 변동 이력 30,000건을 추가하고 ANALYZE 합니다.
--   2) 화면에서 자주 쓰는 질의 3개를 인덱스 없이(트랜잭션 안에서 DROP 후 ROLLBACK) / 인덱스로 각각 EXPLAIN ANALYZE 합니다.
--        2) 기간별 최신 변동 페이지          idx_movements_created_id
--        3) 재료 1개의 기간별 변동 이력      idx_movements_ingredient_created
--        4) 출고 시 FIFO 로트 선택           idx_inventory_lots_fifo
--   3) 마지막에 시험 데이터를 삭제합니다. (남겨 두려면 맨 아래 정리 블록을 지우세요)
-- 운영 DB에서는 실행하지 마세요.
\set ON_ERROR_STOP on
\timing off

\echo '=== 1) 시험 데이터 생성: 재료 50개, 로트 30,000건, 변동 이력 30,000건 ==='
BEGIN;
INSERT INTO app_users(username,password_hash,role) VALUES ('bench_user','bench-not-a-login','staff');
INSERT INTO storage_locations(owner_id,name) SELECT id,'벤치창고' FROM app_users WHERE username='bench_user';
INSERT INTO ingredients(owner_id,name,unit,threshold,archived_at)
SELECT u.id, '성능시험용-'||g, 'g', 0, now() FROM app_users u, generate_series(1,50) g WHERE u.username='bench_user';

-- 재료마다 로트 600개. 대부분 소진(remaining=0)되고 마지막 몇 개만 남아 있는 실제 운영 모양을 흉내 낸다.
INSERT INTO inventory_lots(ingredient_id,owner_id,location_id,received_at,received_by,expires_on,initial_amount,remaining,request_key,request_hash)
SELECT i.id, i.owner_id, s.id, timestamptz '2026-01-01 00:00+09' + (g * interval '10 hours'), i.owner_id,
       date '2027-12-31', 10, CASE WHEN g > 595 THEN 10 ELSE 0 END, gen_random_uuid(), 'bench'
FROM ingredients i JOIN storage_locations s ON s.owner_id=i.owner_id, generate_series(1,600) g
WHERE i.name LIKE '성능시험용-%';
UPDATE ingredients i SET stock=(SELECT SUM(remaining) FROM inventory_lots l WHERE l.ingredient_id=i.id)
WHERE i.name LIKE '성능시험용-%';

INSERT INTO stock_movements(ingredient_id,delta,reason,actor_id,created_at,unit_snapshot)
SELECT (SELECT min(id) FROM ingredients WHERE name LIKE '성능시험용-%') + (g % 50),
       CASE WHEN g%2=0 THEN 10 ELSE -10 END,
       CASE WHEN g%2=0 THEN 'RECEIPT' ELSE 'USE' END,
       (SELECT id FROM app_users WHERE username='bench_user'),
       timestamptz '2026-09-01 00:00+09' + (g * interval '4 minutes'),  -- 약 83일에 고르게 분포
       'g'
FROM generate_series(1,30000) AS g;
COMMIT;
ANALYZE ingredients; ANALYZE inventory_lots; ANALYZE stock_movements;
SELECT (SELECT count(*) FROM stock_movements) AS stock_movements_rows, (SELECT count(*) FROM inventory_lots) AS inventory_lots_rows;
SELECT min(id) AS target_ingredient FROM ingredients WHERE name='성능시험용-7' \gset

-- 시각과 대상 재료를 고정해 두 실행이 같은 조건을 쓰도록 합니다.

\echo '=== 2-a) 기간별 최신 변동 (명세서 QRY-039): 인덱스 idx_movements_created_id 없이 ==='
BEGIN;
DROP INDEX idx_movements_created_id;
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT id,created_at,ingredient_id,delta,reason FROM stock_movements
WHERE created_at >= timestamptz '2026-11-01 00:00+09' AND created_at < timestamptz '2026-11-02 00:00+09'
ORDER BY created_at DESC,id DESC LIMIT 20;
ROLLBACK;

\echo '=== 2-b) 기간별 최신 변동: 인덱스 idx_movements_created_id 사용 ==='
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT id,created_at,ingredient_id,delta,reason FROM stock_movements
WHERE created_at >= timestamptz '2026-11-01 00:00+09' AND created_at < timestamptz '2026-11-02 00:00+09'
ORDER BY created_at DESC,id DESC LIMIT 20;

\echo '=== 3-a) 재료 1개의 최근 30일 변동: 두 인덱스 없이 (idx_movements_ingredient_created, idx_movements_created_id DROP 후 ROLLBACK) ==='
BEGIN;
DROP INDEX idx_movements_ingredient_created;
DROP INDEX idx_movements_created_id;
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT id,created_at,delta,reason FROM stock_movements
WHERE ingredient_id = :target_ingredient
  AND created_at >= timestamptz '2026-10-01 00:00+09' AND created_at < timestamptz '2026-10-31 00:00+09'
ORDER BY created_at DESC;
ROLLBACK;

\echo '=== 3-b) 재료 1개의 최근 30일 변동: 인덱스 idx_movements_ingredient_created 사용 ==='
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT id,created_at,delta,reason FROM stock_movements
WHERE ingredient_id = :target_ingredient
  AND created_at >= timestamptz '2026-10-01 00:00+09' AND created_at < timestamptz '2026-10-31 00:00+09'
ORDER BY created_at DESC;

-- 같은 조건(remaining > 0)의 다른 부분 인덱스(location, expiry)도 플래너가 고를 수 있으므로
-- 두 실행 모두 그 인덱스를 트랜잭션 안에서 잠시 지워 FIFO 인덱스 효과만 비교한다.
\echo '=== 4-a) 출고 시 FIFO 로트 선택 (create_usage, 명세서 QRY-013): 로트 부분 인덱스 3개 없이 (DROP 후 ROLLBACK) ==='
BEGIN;
DROP INDEX idx_inventory_lots_fifo;
DROP INDEX idx_inventory_lots_location;
DROP INDEX idx_inventory_lots_expiry;
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT id,remaining FROM inventory_lots
WHERE ingredient_id = :target_ingredient AND remaining > 0 AND expires_on >= date '2026-12-29'
ORDER BY received_at,id;
ROLLBACK;

\echo '=== 4-b) 출고 시 FIFO 로트 선택: 부분 인덱스 idx_inventory_lots_fifo (WHERE remaining > 0)만 사용 ==='
BEGIN;
DROP INDEX idx_inventory_lots_location;
DROP INDEX idx_inventory_lots_expiry;
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT id,remaining FROM inventory_lots
WHERE ingredient_id = :target_ingredient AND remaining > 0 AND expires_on >= date '2026-12-29'
ORDER BY received_at,id;
ROLLBACK;

\echo '=== 5) 시험 데이터 정리 ==='
BEGIN;
DELETE FROM stock_movements WHERE ingredient_id IN (SELECT id FROM ingredients WHERE name LIKE '성능시험용-%');
DELETE FROM inventory_lots WHERE ingredient_id IN (SELECT id FROM ingredients WHERE name LIKE '성능시험용-%');
DELETE FROM ingredients WHERE name LIKE '성능시험용-%';
DELETE FROM storage_locations WHERE owner_id=(SELECT id FROM app_users WHERE username='bench_user');
DELETE FROM app_users WHERE username='bench_user';
COMMIT;
ANALYZE ingredients; ANALYZE inventory_lots; ANALYZE stock_movements;
