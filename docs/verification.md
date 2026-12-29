# FreshStock 검증 기록

## 0. 2026-12-29 구조 변경 후 재검증

성적 피드백 반영(예약 테이블 삭제, 보관 위치 FK, 처리자 열, 입고 요청 키, 총재고 지연 제약, CTE 분석 질의, 인덱스 비교 3개)과 사용자별 재고 분리 후 다시 확인했다. 환경: Windows 로컬, PostgreSQL 16.2(pgserver 내장 빌드, Docker 아님), Python 3.12, Node 26.

| 확인 | 결과 |
|---|---|
| 자동 테스트 `backend/tests/test_fresh.py` | **26 passed**, 경고 1개(Starlette 비권장 API). 예약 테스트 6개 삭제, 사용자 분리·입고 멱등성·동시 입고·처리자 기록·CTE 분석·알림 테스트 추가 |
| 빈 DB에 `schema.sql` → `seed.sql` | 오류 없음. 테이블 9개, demo_staff 8종(상추 1,500g, 양파 1,800g)·demo_owner 3종, 로트 15, 출고 9, 실사 1, 변동 이력 26, 총재고 불일치 0 |
| `analysis_queries.sql` (demo_staff, demo_owner) | 3개 질의 모두 실행. 예: 계란 일평균 1.2개·남은 18.3일, 재귀 CTE로 7일 일별 재고 |
| `bench_explain.sql` | 아래 표. 실행 후 시험 데이터 정리 확인 |
| 마이그레이션 `per_user_inventory_migration.sql` | 변경 전 스키마·시드 + 계정 3개 DB에 적용 성공. 결과 구조(열·제약·인덱스·트리거·RLS)가 새 `schema.sql`과 동일. 재고 8종·로트 12개는 첫 관리자 소유, 나머지 계정은 빈 재고 + 기본 위치 4곳, 불일치 0. 예약 행이 있으면 오류로 중단되고 아무것도 바뀌지 않음 |
| 실행 중 API (uvicorn) | demo_owner는 demo_staff 재고를 볼 수 없음(로트 `[]`, 출고 404). 같은 요청 키 입고 2회 → 1회만 반영(`replayed: true`), 키 없는 입고 422. 출고 이력·실사 이력에 처리자 표시. 담당자 재료 삭제 403 |
| `scripts/demo_concurrent_usage.py` | 150g 동시 출고 2건 중 1건 201, 1건 409, 최종 50g, 불일치 0 |
| 프런트엔드 | `npm run build` 성공. 브라우저에서 demo_staff 로그인, 출고 이력 "처리자" 열 표시, 입고 저장 시 `Idempotency-Key`와 함께 200 |

| 인덱스 비교 (시험 로트 30,000·이력 30,000) | 인덱스 없음 | 인덱스 사용 |
|---|---|---|
| 기간별 최신 변동 20건 `idx_movements_created_id` | Seq Scan + top-N Sort, 버퍼 310, 1.517 ms | Index Scan, 버퍼 3, 0.019 ms |
| 재료 1개의 30일 이력 `idx_movements_ingredient_created` | Seq Scan + Sort, 버퍼 310, 1.566 ms | Bitmap Index Scan, 버퍼 118, 0.177 ms |
| FIFO 로트 선택 `idx_inventory_lots_fifo` (부분 인덱스) | Seq Scan(30,010행 제거), 버퍼 858, 2.182 ms | Bitmap Index Scan, 버퍼 5, 0.023 ms |

검증 중 발견해 고친 문제: 총재고 검사 트리거 함수가 `CASE`로 `NEW.id`/`NEW.ingredient_id`를 고르면 PL/pgSQL이 두 분기를 모두 해석해 실패해서 `IF`로 바꿨다. FIFO 비교에서 같은 조건의 다른 부분 인덱스가 선택되어 두 실행 모두 그 인덱스를 잠시 지우도록 고쳤다. `scripts/demo_rollback.py`는 Docker가 필요해 이번에는 실행하지 않았다.

아래 1~3번은 변경 전(2026-12-16~18) 기록이다.

2026-12-18에 최종 제출 구성(`sql/`, `.env`)으로 아래 1~3번을 다시 실행했다. 자동 테스트 26개 통과, 빈 DB 재현 성공, 인덱스 실험은 버퍼 310 → 3(5.644 ms → 0.107 ms)이었다. `scripts/demo_concurrent_usage.py`는 1건만 성공(최종 50g), `scripts/demo_rollback.py`는 양파 1800g → 1300g으로 둘 다 정합성 불일치 0건이었다.

## 1. 격리된 PostgreSQL 자동 테스트 (2026-12-16)

`docker compose`로 띄운 PostgreSQL 16 컨테이너 안에 별도 DB `fresh_test`를 만들어 실행했다. `backend/tests/test_fresh.py`는 테스트마다 public 스키마를 초기화하고 `sql/schema.sql`로 다시 만들므로 절대 운영 DB에서 실행하면 안 된다.

결과: **26 passed, 경고 1개** (Starlette 외부 라이브러리의 비권장 API 경고). 26개 중 예약 관련 7개는 웹 화면에서 제거한 호환용 예약 API를 대상으로 한다.

| 확인 | 준비·동작 | 자동 검증 결과 | 테스트 |
|---|---|---|---|
| 동시 출고와 취소 | 유효 재고 200g에 각각 150g인 두 요청을 동시에 전송 | 성공 1건(201), 부족 1건(409); 취소 후 재고 200g, 중복 취소 거부 | `test_concurrent_and_cancel` |
| 재시도·강제 오류 롤백 | 같은 요청 키 재전송, 변동 이력 INSERT에서 오류 발생 | 재시도는 1건만 기록, 오류 후 재고가 오류 직전 190g으로 유지 | `test_retry_and_error_rollback` |
| FIFO/FEFO | 입고일과 유통기한이 다른 두 로트 | FIFO는 먼저 입고한 로트, FEFO는 먼저 만료되는 로트를 배정 | `test_fifo_fefo` |
| 실사 동시성·멱등성 | 같은 로트를 두 요청이 동시에 실사, 오래된 값으로 제출 | 1건만 성공, 변경된 상태의 제출은 409 | `test_simultaneous_counts_only_one_succeeds`, `test_count_is_audited_idempotent_and_rejects_stale_values` |
| 실사 강제 오류 | 조정 변동 이력 INSERT에서 오류 발생 | 로트 100g, 총 재고 200g 유지, 조정 이력 0건 | `test_count_rolls_back_if_movement_fails` |
| 단위 변경 | 동시 단위 변경, 과거 이력 조회 | 오래된 버전 요청 거부, 과거 이력은 당시 단위(g) 유지 | `test_unit_change_keeps_numbers_and_preserves_history_units`, `test_simultaneous_unit_changes_reject_stale_version` |
| 검색과 통계 | 동일 재료의 출고 10g, 20g | 날짜·재료·유형 필터 2건, 페이지 분리, 합계 -30g, 잘못된 날짜 거부 | `test_reports_filter_pagination_and_unit_separation` |
| 계정과 역할 | 가입·로그인, 잘못된 관리자 코드, 중복 아이디, 담당자의 관리자 API 호출 | 403, 409, 담당자 관리자 API 403 | `test_account_login_and_server_role_checks` |
| 잘못된 입력 (API) | 음수 수량, 지난 유통기한, 없는 위치·재료, 중복·빈 이름, 0 출고, 재고 초과 | 422/404/409로 거부, 재고·로트·출고·이력 변화 없음 | `test_invalid_api_inputs_are_rejected_without_changes` |
| 무결성 제약 (DB) | SQL로 CHECK·FK·UNIQUE 위반 행 직접 입력 | CheckViolation 4건, ForeignKeyViolation 1건, UniqueViolation 1건, 데이터 변화 없음 | `test_db_constraints_reject_invalid_rows` |
| 재고 정합성 | 총 재고와 로트 합계를 일부러 어긋나게 함 | 불일치 1건과 차이 표시, DB 변경 없음 | `test_stock_consistency_detects_mismatch_without_modifying_stock` |

재현 방법은 README의 "데이터 일관성 검증"을 따른다.

## 2. 스키마·초기 데이터 재현 (2026-12-16)

빈 Docker 볼륨에서 `docker compose up --build`로 시작했을 때 `01-schema.sql`(= `sql/schema.sql`)과 `02-seed.sql`(= `sql/seed.sql`)이 오류 없이 실행되었다.

- 초기 데이터: 식재료 8종, 입고 로트 12개, 출고 7건(취소 1건), 실사 1건, 변동 이력 21건
- 정합성 검사 API(`/api/reports/stock-consistency`): 불일치 0건
- 재료 목록을 처음 조회하면 이미 만료된 대파 로트 1개가 자동 폐기(DISPOSE)되고, 계란·두부·대파·토마토가 부족 재고로 표시됨
- 유통기한 알림: 당일 만료(TODAY) 1건, 3일 이내(SOON) 3건
- 담당자 가입·로그인 성공, 잘못된 관리자 코드 403, 올바른 코드로 관리자 가입 201, 담당자의 보관 위치 삭제 403

## 3. 기간 조회 인덱스 실험 (2026-12-16)

`sql/bench_explain.sql`로 재현한다. 로컬 Docker PostgreSQL 16에 시험용 변동 이력 30,000건(약 83일에 고르게 분포)을 추가하고 ANALYZE한 뒤, 같은 고정 기간(하루)·최신순 20건 조회를 비교했다. "인덱스 없음"은 트랜잭션 안에서 `idx_movements_created_id`를 DROP하고 측정한 뒤 ROLLBACK하여 실제 인덱스는 유지했다. 시험 데이터는 측정 후 삭제했다.

```sql
SELECT id,created_at,ingredient_id,delta,reason FROM stock_movements
WHERE created_at >= timestamptz '2026-11-01 00:00+09' AND created_at < timestamptz '2026-11-02 00:00+09'
ORDER BY created_at DESC,id DESC LIMIT 20;
```

| 조건 | 실행 계획 | 읽은 버퍼 | 실행 시간 |
|---|---|---|---|
| `idx_movements_created_id` 없음 | Seq Scan(29,662행 필터로 제거) → top-N Sort → Limit | shared hit 310 | 4.813 ms |
| `idx_movements_created_id (created_at DESC, id DESC)` | Index Scan → Limit (정렬 생략, 20행만 읽음) | shared hit 3 | 0.068 ms |

인덱스가 조회 조건과 정렬 순서를 모두 만족하므로 전체 스캔과 정렬 없이 필요한 20행만 읽는다. 시간은 캐시 상태에 따라 달라지므로 비교의 핵심 근거는 실행 계획과 읽은 버퍼 수다. 이 실험은 목록 조회 부분만 대상으로 하며 COUNT·집계 질의의 성능까지 보여 주지는 않는다.

## 4. 접근 제어

- 계정은 `app_users`에 저장하고, 비밀번호는 사용자별 무작위 salt와 PBKDF2-HMAC-SHA256(600,000회)로 해시한다.
- 로그인하면 `AUTH_SIGNING_SECRET`으로 서명한 1시간짜리 토큰을 발급한다. 보호 API는 요청마다 토큰을 검증하고 DB에서 계정 활성 상태와 역할을 다시 조회한다.
- 재료 삭제·복구, 단위 변경, 보관 위치 삭제, 보관 처리 재료 조회는 관리자만 사용할 수 있다. 서버가 검사하며 담당자 요청은 403으로 거부한다.
- 관리자 가입에는 서버 환경변수 `AUTH_ADMIN_CODE`와 일치하는 코드가 필요하다.
- 모든 SQL은 매개변수 바인딩(`%s`)으로 실행한다. 비밀값은 환경변수로 분리한다(`.env.example` 참고).
- 미구현: 비밀번호 재설정, MFA, 관리자의 계정 관리 화면, 발급 토큰의 서버 측 즉시 폐기.
