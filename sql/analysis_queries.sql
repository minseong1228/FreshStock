-- FreshStock CTE 분석 질의 (시연·보고서용)
-- 사용법 (로컬 Docker, seed.sql 실행 후):
--   docker compose cp sql/analysis_queries.sql db:/tmp/analysis_queries.sql
--   docker compose exec db psql -U freshstock -d freshstock -P pager=off -v owner=demo_staff -f /tmp/analysis_queries.sql
-- 모든 질의는 :owner 계정이 소유한 재고만 분석합니다.
\set ON_ERROR_STOP on

\echo '=== A-1) 재료별 소진 속도·폐기율·남은 일수 (최근 30일) ==='
-- API GET /api/reports/ingredient-analysis 와 같은 질의입니다.
WITH period AS (
    SELECT now() - interval '30 days' AS since, 30 AS days
), owned AS (
    SELECT i.id, i.name, i.unit, i.threshold
    FROM ingredients i JOIN app_users u ON u.id = i.owner_id
    WHERE u.username = :'owner' AND i.archived_at IS NULL
), flows AS (
    SELECT m.ingredient_id,
           COALESCE(SUM(m.delta) FILTER (WHERE m.reason = 'RECEIPT'), 0)                 AS received,
           -COALESCE(SUM(m.delta) FILTER (WHERE m.reason IN ('USE','USE_CANCEL')), 0)    AS used,
           -COALESCE(SUM(m.delta) FILTER (WHERE m.reason = 'DISPOSE'), 0)                AS disposed
    FROM stock_movements m JOIN owned o ON o.id = m.ingredient_id, period p
    WHERE m.created_at >= p.since
    GROUP BY m.ingredient_id
), usable AS (
    SELECT l.ingredient_id, SUM(l.remaining) AS usable_stock
    FROM inventory_lots l JOIN owned o ON o.id = l.ingredient_id
    WHERE l.remaining > 0 AND l.expires_on >= (now() AT TIME ZONE 'Asia/Seoul')::date
    GROUP BY l.ingredient_id
)
SELECT o.name, o.unit,
       COALESCE(u.usable_stock, 0)                                            AS usable_stock,
       COALESCE(f.received, 0) AS received, COALESCE(f.used, 0) AS used, COALESCE(f.disposed, 0) AS disposed,
       ROUND(COALESCE(f.used, 0) / p.days, 2)                                 AS avg_daily_use,
       CASE WHEN COALESCE(f.used, 0) > 0
            THEN ROUND(COALESCE(u.usable_stock, 0) / (f.used / p.days), 1) END AS days_left,
       CASE WHEN COALESCE(f.received, 0) > 0
            THEN ROUND(100 * COALESCE(f.disposed, 0) / f.received, 1) END      AS dispose_rate_pct
FROM owned o CROSS JOIN period p
LEFT JOIN flows f ON f.ingredient_id = o.id
LEFT JOIN usable u ON u.ingredient_id = o.id
ORDER BY days_left NULLS LAST, o.name;

\echo '=== A-2) 일별 재고 추이: 오늘 재고에서 변동을 거꾸로 빼서 최근 7일 말 재고 계산 (재귀 CTE) ==='
WITH RECURSIVE days(d) AS (
    SELECT (now() AT TIME ZONE 'Asia/Seoul')::date
    UNION ALL
    SELECT d - 1 FROM days WHERE d > (now() AT TIME ZONE 'Asia/Seoul')::date - 6
), owned AS (
    SELECT i.id, i.name, i.unit, i.stock
    FROM ingredients i JOIN app_users u ON u.id = i.owner_id
    WHERE u.username = :'owner' AND i.archived_at IS NULL
), daily AS (
    SELECT m.ingredient_id, (m.created_at AT TIME ZONE 'Asia/Seoul')::date AS d, SUM(m.delta) AS delta
    FROM stock_movements m JOIN owned o ON o.id = m.ingredient_id
    GROUP BY 1, 2
)
SELECT o.name, days.d AS day, o.unit,
       o.stock - COALESCE((SELECT SUM(x.delta) FROM daily x
                           WHERE x.ingredient_id = o.id AND x.d > days.d), 0) AS stock_at_end_of_day
FROM owned o CROSS JOIN days
ORDER BY o.name, days.d;

\echo '=== A-3) 처리자별 작업량: 최근 30일 입고·출고·실사 건수와 출고 취소율 ==='
WITH owner_ingredients AS (
    SELECT i.id FROM ingredients i JOIN app_users u ON u.id = i.owner_id WHERE u.username = :'owner'
), receipts AS (
    SELECT received_by AS user_id, count(*) AS receipts
    FROM inventory_lots WHERE ingredient_id IN (SELECT id FROM owner_ingredients)
      AND received_at >= now() - interval '30 days'
    GROUP BY received_by
), usages AS (
    SELECT used_by AS user_id, count(*) AS usages, count(*) FILTER (WHERE status = 'CANCELLED') AS cancelled
    FROM stock_usages WHERE ingredient_id IN (SELECT id FROM owner_ingredients)
      AND created_at >= now() - interval '30 days'
    GROUP BY used_by
), counts AS (
    SELECT adjusted_by AS user_id, count(*) AS counts
    FROM stock_adjustments WHERE ingredient_id IN (SELECT id FROM owner_ingredients)
      AND created_at >= now() - interval '30 days'
    GROUP BY adjusted_by
), actors AS (
    SELECT user_id FROM receipts UNION SELECT user_id FROM usages UNION SELECT user_id FROM counts
)
SELECT u.username, u.role,
       COALESCE(r.receipts, 0) AS receipts, COALESCE(s.usages, 0) AS usages, COALESCE(c.counts, 0) AS counts,
       CASE WHEN COALESCE(s.usages, 0) > 0 THEN ROUND(100.0 * s.cancelled / s.usages, 1) END AS cancel_rate_pct
FROM actors a JOIN app_users u ON u.id = a.user_id
LEFT JOIN receipts r ON r.user_id = a.user_id
LEFT JOIN usages s ON s.user_id = a.user_id
LEFT JOIN counts c ON c.user_id = a.user_id
ORDER BY u.username;