# FreshStock 최종 시연 절차

로컬 Docker 기준이다. 명령은 저장소 폴더에서 실행한다.

## 0. 준비 (시연 전)

```powershell
python scripts/make_env.py
docker compose down -v
docker compose up --build
```

- `-v`로 볼륨을 지우면 스키마(`sql/schema.sql`)와 시연용 초기 데이터(`sql/seed.sql`)가 처음부터 다시 입력된다. → **재현 가능한 스키마 생성·초기 데이터 입력** 시연
- 초기 데이터에 시연 계정 2개가 들어 있다. 비밀번호는 둘 다 `freshstock-demo-2026`(로컬 시연 전용)이다.
  - `demo_staff`: 재고 담당자(직원). 식당 A 재고 8종
  - `demo_owner`: 관리자(사장). 식당 B 재고 3종. 같은 이름의 상추도 demo_staff의 상추와 별개 재고다.
- 새 계정을 만들면 빈 재고와 기본 보관 위치 4곳으로 시작한다. 관리자 가입에는 `.env`의 `AUTH_ADMIN_CODE` 값이 필요하다.

## 0-1. 사용자별 재고 확인

1. `demo_staff`로 로그인 → 재고 8종, 상추 1,500g
2. 로그아웃 후 `demo_owner`로 로그인 → 쌀·김치·상추 3종, 상추 200g. demo_staff의 재고는 보이지 않는다.
3. 출고 이력·실사 이력의 "처리자" 열에 작업한 계정이 표시된다.

## 1. 정상 실행과 결과 검증

1. 담당자로 로그인 → 재고 화면에서 초기 데이터 8종, 부족 재고 표시 확인
2. 상추 입고(예: 300g, 7일 뒤, 야채칸) → 재고 증가 확인
3. 상추 출고(FEFO, 200g) → 출고 이력, 로트별 차감 확인
4. 재고 변동·통계 화면에서 오늘 기간으로 조회 → 입고 +300, 출고 -200 확인
5. 통계·보고서의 정합성 검사 → 불일치 0건

## 2. 잘못된 입력

화면에서 아래를 입력하면 거부되고 재고는 그대로다.

| 입력 | 결과 |
|---|---|
| 입고 수량 -5 또는 0 | 422 |
| 지난 유통기한으로 입고 | 422 "지난 유통기한으로 입고할 수 없습니다." |
| 이미 있는 이름(상추)으로 재료 등록 | 409 |
| 사용 가능 재고보다 많은 출고 | 409 "사용 가능한 재고가 부족합니다." |
| 담당자가 보관 위치 삭제·단위 변경 | 403 "관리자만 사용할 수 있습니다." |

DB 제약 자체도 보여 주려면 psql에서 직접 위반 SQL을 실행한다.

```powershell
docker compose exec db psql -U freshstock -d freshstock
```
```sql
-- demo_staff(id 1)의 상추(id 1)와 보관 위치 1층(id 1) 기준
INSERT INTO inventory_lots(ingredient_id,owner_id,location_id,received_by,expires_on,initial_amount,remaining,request_key,request_hash)
  VALUES (1,1,1,1,current_date+5,-1,0,gen_random_uuid(),'x');          -- CHECK 위반 (수량 음수)
INSERT INTO inventory_lots(ingredient_id,owner_id,location_id,received_by,expires_on,initial_amount,remaining,request_key,request_hash)
  VALUES (1,1,999,1,current_date+5,10,10,gen_random_uuid(),'x');       -- FK 위반 (등록되지 않은 보관 위치)
INSERT INTO inventory_lots(ingredient_id,owner_id,location_id,received_by,expires_on,initial_amount,remaining,request_key,request_hash)
  VALUES (1,1,5,1,current_date+5,10,10,gen_random_uuid(),'x');         -- FK 위반 (demo_owner의 보관 위치)
INSERT INTO ingredients(owner_id,name,unit) VALUES (1,'상추','g');       -- UNIQUE 위반 (같은 계정의 상추 중복)
UPDATE ingredients SET stock=stock+100 WHERE id=1;                       -- COMMIT 시 CHECK 위반 (총재고 ≠ 로트 합계)
```

## 3. 동시 트랜잭션 (동시 출고)

```powershell
python scripts/demo_concurrent_usage.py --user demo_staff
```

시연용 재료에 200g을 입고하고 150g 출고 2건을 **같은 순간에** 보낸다. 출력 예:

```
[준비] 동시성시연-101530: 200g 입고 (위치 1층)
[실행] 150g 출고 요청 2건을 동시에 보냅니다 (요청 키는 서로 다름)
  요청 1: 201 성공 - 출고 ID 9
  요청 2: 409 거부 - 사용 가능한 재고가 부족합니다.
[결과] 최종 재고 50g, 정합성 불일치 0건 -> 기대대로 1건만 성공
```

설명: 두 요청 모두 `SELECT … FROM ingredients WHERE id=? FOR UPDATE`로 같은 재료 행을 잠그려 한다. 먼저 잠근 요청이 차감·커밋할 때까지 다른 요청은 기다리고, 잠금을 얻은 뒤에는 이미 줄어든 50g을 읽어 409로 거부된다. 그래서 재고가 음수가 되거나 두 번 차감되는(갱신 손실) 일이 없다.

## 4. 실행 중 중단 (롤백)

트랜잭션 도중 DB 세션이 강제로 끊기면 커밋되지 않은 변경이 모두 롤백되고, 그 사이 기다리던 요청은 정상 처리된다. 명령 하나로 보려면 `python scripts/demo_rollback.py --user demo_staff`를 실행한다. 손으로 단계별로 보이려면 아래처럼 PowerShell 창을 나누어 사용한다.

**창 A**: 트랜잭션을 시작해 양파 출고를 반쯤 처리한 상태로 멈춘다.

```powershell
docker compose exec db psql -U freshstock -d freshstock
```
```sql
BEGIN;
SELECT id,stock FROM ingredients WHERE id=2 FOR UPDATE;   -- id 2 = 양파, 행 잠금 (stock 1800)
UPDATE ingredients SET stock=stock-1000 WHERE id=2;
UPDATE inventory_lots SET remaining=remaining-1000 WHERE ingredient_id=2;
SELECT stock FROM ingredients WHERE id=2;                 -- 이 세션 안에서는 800
-- 여기서 COMMIT 하지 않고 멈춘다
```

**브라우저**: 담당자로 양파 500g 출고를 누른다. → 창 A가 양파 행을 잠그고 있어 요청이 **대기 상태**가 된다.

**창 B**: 실행 중인 창 A 세션을 강제로 종료한다(서버 장애·연결 끊김 상황).

```powershell
docker compose exec db psql -U freshstock -d freshstock -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE state = 'idle in transaction' AND datname = 'freshstock';"
```

결과:
- 창 A: `FATAL: terminating connection due to administrator command` → 커밋되지 않은 1000g 차감은 **전부 롤백**
- 브라우저: 대기하던 500g 출고가 바로 성공
- 확인:

```powershell
docker compose exec db psql -U freshstock -d freshstock -c "SELECT id,stock FROM ingredients WHERE id=2;"
```

양파 재고는 1800 → **1300**이다. 창 A의 1000g 차감은 반영되지 않고 정상 출고 500g만 반영된다. 정합성 검사도 불일치 0건이다.

> 창 A를 그냥 닫아도(X 버튼) 연결이 끊기며 같은 결과가 나온다. 응용 프로그램 내부 오류로 인한 롤백은 자동 테스트 `test_retry_and_error_rollback`, `test_count_rolls_back_if_movement_fails`가 검증한다.

## 5. 인덱스와 실행 계획

```powershell
docker compose cp sql/bench_explain.sql db:/tmp/bench_explain.sql
docker compose exec db psql -U freshstock -d freshstock -P pager=off -f /tmp/bench_explain.sql
```

변동 이력 30,000건에서 같은 조회가 인덱스 없이 Seq Scan + Sort(버퍼 310)였다가 인덱스 사용 시 Index Scan(버퍼 3)으로 바뀌는 것을 보여 준다. 시험 데이터는 스크립트 끝에서 삭제된다.
