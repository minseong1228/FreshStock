# FreshStock 사용자 시나리오 및 시스템 구조

- 팀명: FreshStock / 개발: 이민성 (2022112024) / 문서 버전: v2
- 주제: 식재료 로트·유통기한 및 재고 관리
- 범위: 식당의 가상 식재료 데이터. 현재 로그인과 사용자별 권한 구분은 없다.

## 사용자와 업무 규칙

식당 재고 담당자가 식재료, 입고 로트와 보관 위치를 관리하고 출고·취소·실사·이력 조회를 수행한다. 입고량은 양수여야 하고, 유통기한이 지난 로트는 출고하지 않는다. 출고량은 유효 재고 이하여야 하며 FIFO 또는 FEFO 순으로 로트를 차감한다. 하나의 요청 키로 재시도해도 출고는 한 번만 기록한다. 출고는 한 번만 취소할 수 있고, 취소할 때 이미 만료된 수량은 사용 가능 재고가 아니라 폐기로 기록한다. 단위 변경은 수량 환산이 아니고 이력에는 당시 단위를 보존한다.

## 사용자 시나리오

### SC-01 입고와 출고
담당자는 식재료를 등록하고 수량·유통기한·보관 위치를 입력해 입고한다. 출고 화면에서 재료·사용량·FIFO/FEFO를 선택한다. 서버는 재료와 유효 로트를 잠그고 출고 및 로트 배정과 변동 이력을 같은 트랜잭션에 저장한다. 성공하면 재고가 줄고 이력에서 확인할 수 있다.

### SC-02 재고 부족과 동시 출고 (예외)
유효 재고 200g에 대해 서로 다른 요청 두 건이 각각 150g을 동시에 출고한다. 첫 요청은 성공하며 다른 요청은 부족으로 거부된다. 성공한 1건의 재고와 이력만 남고 재고는 음수가 되지 않는다.

### SC-03 재고 실사
담당자는 로트의 현재 수량과 실제 수량, 조정 사유를 입력한다. 서버는 확인한 재고가 그 사이 바뀌었는지 검사하고 수량·실사·변동 이력을 한 트랜잭션으로 기록한다. 변경된 상태에서 제출하면 409를 반환한다.

### SC-04 출고 취소와 이력 조회
담당자는 출고 이력에서 확정 출고를 취소한다. 로트별 차감량을 기준으로 아직 유효한 수량만 복구하고, 기한이 지난 수량은 폐기한다. 재고 변동·통계 화면에서 기간·식재료·변동 유형을 지정해 합계와 이력을 확인한다.

## UML 유스케이스

```plantuml
@startuml
left to right direction
actor "재고 담당자" as User
rectangle FreshStock {
 usecase "식재료·보관 위치 관리" as A
 usecase "로트 입고" as B
 usecase "FIFO·FEFO 출고 및 취소" as C
 usecase "재고 실사" as D
 usecase "냉장고·유통기한 확인" as E
 usecase "변동 검색·통계" as F
}
User --> A
User --> B
User --> C
User --> D
User --> E
User --> F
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

React + Vite, FastAPI, PostgreSQL을 사용한다. `ingredients`는 재료·총 재고, `inventory_lots`는 입고별 잔량과 기한, `storage_locations`는 보관 위치, `stock_usages`는 출고, `usage_lot_allocations`는 출고와 로트의 배정, `stock_movements`는 변동 이력, `stock_adjustments`는 실사, `ingredient_unit_changes`는 단위 변경을 저장한다. 각 테이블의 실제 PK·FK·UNIQUE·CHECK는 `db/fresh_schema.sql`을 기준으로 한다. 예약 기능은 웹 화면에서 제거했으나 과거 호환용 `pickup_slots`, `reservations`, `reservation_lot_allocations` 테이블과 API는 아직 남아 있다. 삭제했다고 주장하지 않는다.

기본 함수 종속 예시는 `ingredients.id → name, unit, threshold`, `inventory_lots.id → ingredient_id, received_at, expires_on, location, initial_amount, remaining`, `(usage_id, lot_id) → amount`이다. 로트와 출고의 다대다 관계를 배정 테이블로 나눈다. 다만 `ingredients.stock`은 로트 잔량 합계를 중복 저장하는 의도적 비정규화다. 트랜잭션에서 함께 갱신하지만 DB 제약만으로 두 테이블의 합계 일치를 보장하지는 못하므로 오류·동시성 테스트와 주기적 대조가 필요하다. `inventory_lots.location`은 위치명 문자열이며 `storage_locations`에 대한 FK가 아니라 애플리케이션 검증에 의존한다. 따라서 전체 스키마가 엄밀하게 3NF라고 단정하지 않는다.

입고·출고·취소·실사는 각각 DB 트랜잭션으로 처리하며 매개변수 바인딩을 사용한다. 재료 행을 우선 잠가 같은 재료의 동시 갱신을 직렬화한다. DB 연결은 격리 수준을 따로 지정하지 않으므로 서버 기본값을 따른다. PostgreSQL이 교착 상태를 감지하고 롤백하지만 애플리케이션 자동 재시도는 없다. 만료 로트 정리는 별도 트랜잭션이며 요청 실패와 독립적으로 커밋될 수 있다.

인덱스: FIFO `idx_inventory_lots_fifo`, 기한 `idx_inventory_lots_expiry`, 이력의 식재료·시간 `idx_movements_ingredient_created`, 기간·정렬 `idx_movements_created_id`. 기간 조회 인덱스 실험은 `docs/verification.md`에 기록한다. 수량은 재료·기록 당시 단위·변동 유형별로 집계하며 이종 단위는 합산하지 않는다.

Docker 실행과 환경변수는 README를 따른다. 역할 분담: 이민성 1인이 요구 분석, 설계, 구현, 테스트와 문서를 수행한다. 사용자 인증과 권한 관리는 구현되지 않았으며 가상 데이터만 사용한다.

첫 화면의 AI 검색은 질문과 등록된 식재료·보관 위치 이름을 Gemini에 전달해 검색 의도를 해석한다. 재고 변동 수량은 서버의 DB 조회 결과를 사용하며, 재료 등록이나 입고는 사용자가 입력 내용을 확인한 후 실행한다. API 키는 서버 환경변수에 저장한다. AI 없이도 기본 재고 화면을 사용할 수 있다.
