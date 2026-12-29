# FreshStock 사용자 시나리오 및 시스템 구조

- 팀명: FreshStock / 개발: 이민성 (2022112024) / 문서 버전: v9 (2026-12-29 성적 피드백 반영, 사용자별 재고)
- 주제: 식재료 로트·유통기한 및 재고 관리
- 범위: 식당의 가상 식재료 데이터. DB 사용자 계정 및 역할별 접근 제어와 재고 정합성 검사를 포함한다.

## 사용자와 업무 규칙

### 쉽게 설명하면 (비전공자용)

FreshStock의 "사용자"는 식당에서 이 프로그램에 로그인하는 사람이다. 사람마다 계정(아이디·비밀번호)이 하나씩 있고, 계정마다 자기 재고 장부를 따로 가진다. 그래서 A 계정이 등록한 상추와 B 계정이 등록한 상추는 이름이 같아도 서로 다른 재고이며, 다른 계정의 재고는 보이지도 바뀌지도 않는다.

| 역할 | 실제 식당에서 | 할 수 있는 일 | 할 수 없는 일 |
|---|---|---|---|
| 재고 담당자 (staff) | 주방 직원 | 재료 등록, 입고, 출고와 출고 취소, 재고 실사, 냉장고·유통기한 확인, 이력·통계 조회 | 재료 삭제·복구, 단위 변경, 보관 위치 삭제 |
| 관리자 (admin) | 사장(점주) | 직원이 하는 모든 일 + 재료 삭제·복구, 단위 변경, 보관 위치 삭제, 삭제된 재료 목록 확인 | — |

관리자 계정은 가입할 때 사장만 아는 관리자 등록 코드가 있어야 만들 수 있다. 입고·출고·취소·실사를 할 때마다 "누가 했는지"가 함께 저장되어, 나중에 이력 화면에서 처리자를 확인할 수 있다.

### 업무 규칙

사용자 역할은 두 가지다. 재고 담당자(staff)는 식재료·입고 로트·보관 위치를 등록하고 출고·취소·실사·이력 조회를 수행한다. 관리자(admin)는 담당자 기능에 더해 재료 삭제·복구, 단위 변경, 보관 위치 삭제를 수행한다. 입고량은 양수여야 하고, 유통기한이 지난 로트는 출고하지 않는다. 출고량은 유효 재고 이하여야 하며 FIFO 또는 FEFO 순으로 로트를 차감한다. 하나의 요청 키로 재시도해도 입고·출고·실사는 한 번만 기록한다. 모든 조회와 변경은 로그인한 계정이 소유한 재고로 제한한다. 출고는 한 번만 취소할 수 있고, 취소할 때 이미 만료된 수량은 사용 가능 재고가 아니라 폐기로 기록한다. 단위 변경은 수량 환산이 아니고 이력에는 당시 단위를 보존한다.

## 사용자 시나리오

### SC-01 입고와 출고
담당자는 식재료를 등록하고 수량·유통기한·보관 위치를 입력해 입고한다. 출고 화면에서 재료·사용량·FIFO/FEFO를 선택한다. 서버는 재료와 유효 로트를 잠그고 출고 및 로트 배정과 변동 이력을 같은 트랜잭션에 저장한다. 성공하면 재고가 줄고 이력에서 확인할 수 있다.

### SC-02 재고 부족과 동시 출고 (예외)
유효 재고 200g에 대해 서로 다른 요청 두 건이 각각 150g을 동시에 출고한다. 첫 요청은 성공하며 다른 요청은 부족으로 거부된다. 성공한 1건의 재고와 이력만 남고 재고는 음수가 되지 않는다.

### SC-03 재고 실사
담당자는 로트의 현재 수량과 실제 수량, 조정 사유를 입력한다. 서버는 확인한 재고가 그 사이 바뀌었는지 검사하고 수량·실사·변동 이력을 한 트랜잭션으로 기록한다. 변경된 상태에서 제출하면 409를 반환한다.

### SC-04 출고 취소와 이력 조회
담당자는 출고 이력에서 확정 출고를 취소한다. 로트별 차감량을 기준으로 아직 유효한 수량만 복구하고, 기한이 지난 수량은 폐기한다. 재고 변동·통계 화면에서 기간·식재료·변동 유형을 지정해 합계와 이력을 확인한다.

### SC-05 사용자 계정과 역할 검사
사용자는 아이디와 비밀번호를 입력해 계정을 만들고 로그인한다. 관리자 계정 가입에는 별도의 관리자 등록 코드가 필요하며, 재고 담당자는 코드 없이 가입한다. 서버는 비밀번호를 사용자별 salt를 사용한 PBKDF2 해시로 저장한다. 로그인 후 1시간 유효한 서명 토큰을 발급하며 보호 API 호출 시 DB의 계정 활성 상태와 역할을 다시 확인한다. 이 조회는 작업 스레드에서 실행하여 여러 요청이 이벤트 루프를 막지 않도록 한다. 담당자의 재료 삭제·복구, 단위 변경, 보관 위치 삭제 등 관리자 전용 API는 403으로 거부한다. 로그아웃은 브라우저 토큰을 삭제한다.

### SC-06 재고 정합성 검사
DB가 `ingredients.stock`(총재고)과 `inventory_lots.remaining` 합계가 다른 상태를 저장하지 않는다. 두 테이블 중 하나만 바꾸고 COMMIT하면 지연 제약 트리거가 오류를 내고 트랜잭션 전체가 롤백된다. 통계·보고서의 정합성 검사 화면은 이를 사용자에게 다시 보여 주는 조회 전용 기능이며, 정상 상태에서 불일치는 항상 0건이다.

### SC-07 사용자별 재고 분리
두 계정이 같은 이름의 재료(상추)를 각자 등록하고 입고한다. 각 계정은 자기 상추만 보고 출고·실사·취소할 수 있으며, 다른 계정의 재료·로트·출고 ID로 요청하면 404를 받는다. 새 계정은 빈 재고와 기본 보관 위치 4곳(1층, 2층, 3층, 야채칸)으로 시작한다.

## UML 유스케이스

```plantuml
@startuml
left to right direction
actor "재고 담당자" as User
actor "관리자" as Admin
User <|-- Admin
rectangle FreshStock {
 usecase "식재료·보관 위치 관리" as A
 usecase "로트 입고" as B
 usecase "FIFO·FEFO 출고 및 취소" as C
 usecase "재고 실사" as D
 usecase "냉장고·유통기한 확인" as E
 usecase "변동 검색·통계" as F
 usecase "계정 생성·로그인" as G
 usecase "재고 정합성 확인" as H
 usecase "재료 삭제·복구" as I
 usecase "단위 변경" as J
 usecase "보관 위치 삭제" as K
}
User --> A
User --> B
User --> C
User --> D
User --> E
User --> F
User --> G
User --> H
Admin --> I
Admin --> J
Admin --> K
@enduml
```

## UML 출고 시퀀스

```mermaid
sequenceDiagram
 actor U as 재고 담당자
 participant UI as React 화면
 participant API as FastAPI
 participant DB as PostgreSQL
 U->>UI: 재료·수량·FIFO/FEFO 선택
 UI->>API: 출고 요청과 요청 식별자
 API->>DB: 트랜잭션, 요청 키 잠금
 API->>DB: 재료 및 유효 로트 FOR UPDATE
 alt 유효 재고 충분
  API->>DB: 출고·로트 배정·재고 변동 저장
  API->>DB: COMMIT
  API-->>UI: 출고 확정
 else 재고 부족 또는 오류
  API->>DB: ROLLBACK
  API-->>UI: 실패 안내
 end
```

## 시스템과 DB

React + Vite, FastAPI, PostgreSQL을 사용한다. `app_users`는 사용자 계정·비밀번호 해시·역할, `ingredients`는 재료·총 재고, `inventory_lots`는 입고별 잔량과 기한, `storage_locations`는 보관 위치, `stock_usages`는 출고, `usage_lot_allocations`는 출고와 로트의 배정, `stock_movements`는 변동 이력, `stock_adjustments`는 실사, `ingredient_unit_changes`는 단위 변경을 저장한다. 각 테이블의 실제 PK·FK·UNIQUE·CHECK는 `sql/schema.sql`을 기준으로 하며, 컬럼별 의미·자료형·키·NULL 허용·기본값·제약조건은 `FreshStock_spec.xlsx`의 DataDictionary 시트(데이터 사전)에 정리했다. 화면이 없어진 예약 기능의 테이블 3개와 API는 삭제했다(테이블 9개).

사용자별 재고: `ingredients`, `storage_locations`, `inventory_lots`는 `owner_id`(→ `app_users`)를 가진다. 재료 이름과 보관 위치 이름은 계정 안에서만 UNIQUE(`(owner_id, name)`)이다. 로트는 복합 FK `(ingredient_id, owner_id) → ingredients(id, owner_id)`, `(location_id, owner_id) → storage_locations(id, owner_id)`로 연결되어, 다른 계정의 재료나 보관 위치를 가리키는 로트는 DB가 거부한다. 처리자는 `inventory_lots.received_by`, `stock_usages.used_by`/`cancelled_by`, `stock_adjustments.adjusted_by`, `ingredient_unit_changes.changed_by`, `stock_movements.actor_id`(서버 자동 폐기만 NULL)에 저장한다.

정규화: 기준 정보·출고·배정 테이블의 비주요 속성은 후보키에만 함수적으로 종속하며 이행 종속이 없으므로 3NF를 만족한다. 기록용 테이블 `stock_movements`, `stock_adjustments`는 `lot_id`로 알 수 있는 `ingredient_id`를 함께 저장하는 의도적 비정규화다. 재료별 이력을 조인 없이 조회하기 위한 것이며, 로트의 재료는 바뀌지 않으므로 갱신 이상이 생기지 않는다. 함수 종속 예시는 `ingredients.id → name, unit, threshold`, `inventory_lots.id → ingredient_id, owner_id, location_id, received_at, received_by, expires_on, initial_amount, remaining`, `(usage_id, lot_id) → amount`이다. 로트와 출고의 다대다 관계를 배정 테이블로 나눈다. `ingredients.stock`은 로트 잔량 합계를 저장하는 의도적 파생 속성이다. 재고 목록·부족 판정마다 로트를 집계하지 않도록 둔 것이며, 로트를 바꾸는 모든 트랜잭션에서 같은 재료 행을 잠그고 함께 갱신한다. 합계 일치는 지연 제약 트리거(`ingredients_stock_matches_lots`, `lots_stock_matches_ingredient`, `DEFERRABLE INITIALLY DEFERRED`)가 COMMIT 시점에 검사해 DB가 강제한다. 한 트랜잭션 안에서 로트와 총재고를 차례로 바꾸는 중간 상태는 허용하고, 어긋난 채 끝나는 트랜잭션만 거부한다. 보관 위치는 `inventory_lots.location_id` FK로 참조하므로 등록되지 않은 위치는 저장할 수 없고, 로트가 참조하는 위치는 삭제할 수 없다.

`owner_id`를 로트에도 둔 것은 복합 FK로 "로트의 재료와 보관 위치가 같은 계정 소유"임을 DB가 검사하기 위한 의도적 중복이다. 로트의 `owner_id`는 재료의 `owner_id`와 FK로 묶여 있어 서로 달라질 수 없다.

입고·출고·취소·실사는 각각 DB 트랜잭션으로 처리하며 매개변수 바인딩을 사용한다. 격리 수준은 PostgreSQL 기본값인 READ COMMITTED를 사용하고, 갱신 손실은 `SELECT … FOR UPDATE` 행 잠금으로 막는다. 재고를 바꾸는 트랜잭션은 모두 재료 행을 먼저 잠근 뒤 로트를 입고·id 순으로 잠그므로 잠금 순서가 같아 교착 상태가 생기지 않는다(출고 취소는 출고 행을 먼저 잠그지만 출고 행을 잠그는 다른 트랜잭션은 없다). 같은 요청 키는 advisory lock과 UNIQUE 제약으로 한 번만 처리한다. 잠금 경합이 짧아 REPEATABLE READ·SERIALIZABLE에서 필요한 직렬화 실패 재시도 없이도 정합성을 지킬 수 있어 READ COMMITTED를 선택했다. 예상하지 못한 교착이 생기면 PostgreSQL이 한쪽을 롤백하고 응용 프로그램은 오류를 반환한다. 만료 로트 정리는 별도 트랜잭션이며 요청 실패와 독립적으로 커밋될 수 있다.

인덱스: FIFO `idx_inventory_lots_fifo`, 기한 `idx_inventory_lots_expiry`, 이력의 식재료·시간 `idx_movements_ingredient_created`, 기간·정렬 `idx_movements_created_id`. 기간 조회 인덱스 실험은 `docs/verification.md`에 기록한다. 수량은 재료·기록 당시 단위·변동 유형별로 집계하며 이종 단위는 합산하지 않는다.

재고 목록, 출고 이력과 알림은 병렬 요청하며 재고 결과가 먼저 도착하면 해당 목록부터 표시한다. 보관 위치 데이터는 필요한 화면을 열 때 조회한다.

Docker 실행과 환경변수는 README를 따른다. 역할 분담: 이민성 1인이 요구 분석, 설계, 구현, 테스트와 문서를 수행한다. 사용자 계정과 역할은 `app_users`에 저장하며 가상 데이터만 사용한다. 비밀번호는 PBKDF2 해시로 저장하고 서버 환경 변수에 관리자 등록 코드와 토큰 서명키를 둔다.

첫 화면의 AI 검색은 질문과 등록된 식재료·보관 위치 이름을 Gemini에 전달해 검색 의도를 해석한다. 재고 변동 수량은 서버의 DB 조회 결과를 사용하며, 재료 등록이나 입고는 사용자가 입력 내용을 확인한 후 실행한다. API 키는 서버 환경변수에 저장한다. AI 없이도 기본 재고 화면을 사용할 수 있다.

## 계정 인증과 권한

- `app_users`는 `id` PK, `username` UNIQUE, `password_hash`, `role` CHECK, `active`, `created_at`을 가진다. 재고를 소유하는 테이블(`owner_id`)과 처리자 열(`received_by`, `used_by`, `cancelled_by`, `adjusted_by`, `changed_by`, `actor_id`)이 이 테이블을 FK로 참조한다.
- `POST /api/auth/register`는 계정 이름 중복을 검증하고 사용자별 salt와 PBKDF2-HMAC-SHA256으로 비밀번호를 해시한다. 관리자 가입은 환경 변수 `AUTH_ADMIN_CODE` 검증이 필요하다.
- `POST /api/auth/login`은 DB에서 계정을 조회하여 비밀번호 해시를 검증하고 `AUTH_SIGNING_SECRET`으로 서명된 1시간 토큰을 발급한다. `protect_api`는 토큰 검증 후 현재 계정과 역할을 DB에서 확인한다.
- Supabase의 `app_users`는 RLS가 활성화되어 있으며 외부 Data API 역할에 직접 조회 권한을 부여하지 않는다. FastAPI는 서버의 DB 연결을 사용한다.
- 비밀번호 재설정, MFA, 관리자 계정 관리 화면, 분산 환경 로그인 제한, 로그아웃 시 발급 토큰의 서버 측 즉시 폐기는 구현하지 않았다. 관리자 코드 노출 시 관리자 계정이 생성될 수 있다.

## 검증과 발표 전 확인

기존 격리 테스트 DB 기록에는 200g 재고에 대한 150g 동시 출고 2건 중 1건 성공·1건 재고 부족, 강제 오류 롤백 등이 기록되어 있다. 2026-12-18 Docker PostgreSQL 16의 격리 테스트 DB에서 인증·권한, 정합성, 잘못된 입력, 무결성 제약을 포함한 자동 테스트 26개가 통과했다(경고 1건). 상세 결과와 인덱스 실행 계획 비교는 `docs/verification.md`에 기록한다. 자동 테스트는 `public` 스키마를 초기화하므로 운영 DB가 아닌 별도 테스트 DB에서만 실행한다. 시연 동영상 링크는 README에 있다.

최종 시연에서는 정상 입고·출고와 결과, 잘못된 입력, 동시 출고와 오류 롤백, 스키마 생성·초기 데이터 입력·실행 절차를 보여준다. 동시 출고는 `scripts/demo_concurrent_usage.py`로 요청 2건을 동시에 보내 보여 주고, 실행 중 중단은 `scripts/demo_rollback.py` 또는 `docs/demo.md`의 절차대로 트랜잭션 도중 psql 세션을 강제 종료해 롤백을 보여 준다. 빈 DB에서 `docker compose up --build`를 실행하면 `sql/schema.sql`과 시연용 초기 데이터 `sql/seed.sql`이 자동으로 입력된다. 시연 계정 `demo_staff`(직원, 식재료 8종·로트 12개·출고 7건·실사 1건)와 `demo_owner`(사장, 식재료 3종·로트 3개·출고 2건)가 서로 다른 재고를 가진다. 인덱스 전후 실행 계획은 `sql/bench_explain.sql`(질의 3개), CTE 분석 질의는 `sql/analysis_queries.sql`로 재현한다.
