-- FreshStock 인덱스 실행 계획 비교 스크립트 (시연·검증용)
-- 사용법 (로컬 Docker):
--   docker compose cp db/bench_explain.sql db:/tmp/bench_explain.sql
--   docker compose exec db psql -U freshstock -d freshstock -P pager=off -f /tmp/bench_explain.sql
-- 하는 일:
--   1) 성능 시험용 재료 1개와 재고 변동 이력 30,000건을 추가하고 ANALYZE 합니다.
--   2) 같은 기간·정렬 조회를 인덱스 없이(트랜잭션 안에서 DROP 후 ROLLBACK) / 인덱스로 각각 EXPLAIN ANALYZE 합니다.
--   3) 마지막에 시험 데이터를 삭제합니다. (남겨 두려면 맨 아래 정리 블록을 지우세요)
-- 운영 DB에서는 실행하지 마세요.
\set ON_ERROR_STOP on
\timing off

\echo '=== 1) 시험 데이터 30,000건 생성 ==='
BEGIN;
INSERT INTO ingredients(name,unit,threshold,archived_at) VALUES ('성능시험용-삭제가능','g',0,now());
INSERT INTO stock_movements(ingredient_id,delta,reason,created_at,unit_snapshot)
SELECT (SELECT id FROM ingredients WHERE name='성능시험용-삭제가능'),
       CASE WHEN g%2=0 THEN 10 ELSE -10 END,
       CASE WHEN g%2=0 THEN 'RECEIPT' ELSE 'USE' END,
       timestamptz '2026-09-01 00:00+09' + (g * interval '4 minutes'),  -- 약 83일에 고르게 분포
       'g'
FROM generate_series(1,30000) AS g;
COMMIT;
ANALYZE stock_movements;
SELECT count(*) AS stock_movements_rows FROM stock_movements;

-- 비교 대상: 재고 변동·통계 화면의 기간 조회 + 최신순 페이지 (QRY-046의 목록 부분)
-- 시각을 고정해 두 실행이 같은 조건을 쓰도록 합니다.

\echo '=== 2-a) 인덱스 idx_movements_created_id 없이 (DROP 후 ROLLBACK, 실제 삭제 안 됨) ==='
BEGIN;
DROP INDEX idx_movements_created_id;
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT id,created_at,ingredient_id,delta,reason FROM stock_movements
WHERE created_at >= timestamptz '2026-11-01 00:00+09' AND created_at < timestamptz '2026-11-02 00:00+09'
ORDER BY created_at DESC,id DESC LIMIT 20;
ROLLBACK;

\echo '=== 2-b) 인덱스 idx_movements_created_id 사용 ==='
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT id,created_at,ingredient_id,delta,reason FROM stock_movements
WHERE created_at >= timestamptz '2026-11-01 00:00+09' AND created_at < timestamptz '2026-11-02 00:00+09'
ORDER BY created_at DESC,id DESC LIMIT 20;

\echo '=== 3) 시험 데이터 정리 ==='
BEGIN;
DELETE FROM stock_movements WHERE ingredient_id=(SELECT id FROM ingredients WHERE name='성능시험용-삭제가능');
DELETE FROM ingredients WHERE name='성능시험용-삭제가능';
COMMIT;
ANALYZE stock_movements;
