# FreshStock — 식재료 재고 관리 시스템

식당의 식재료를 입고 묶음(로트) 단위로 관리하는 웹 응용입니다. 유통기한과 보관 위치를 기록하고 입고순(FIFO)·유통기한순(FEFO)으로 출고합니다. 출고 취소, 재고 실사, 변동 통계, 정합성 검사, 역할별 로그인을 지원합니다. 재고는 계정마다 따로 관리하며, 입고·출고·취소·실사마다 처리한 사용자를 기록합니다.

## 2026-12-29 변경 사항 (성적 피드백 반영)

| 피드백 | 반영 |
|---|---|
| 화면이 없어진 예약 테이블 3개가 남아 있음 | `pickup_slots`, `reservations`, `reservation_lot_allocations`와 예약 API 삭제 (테이블 12개 → 9개) |
| 출고·실사를 처리한 사용자가 남지 않음 | `stock_usages.used_by`/`cancelled_by`, `stock_adjustments.adjusted_by`, `inventory_lots.received_by`, `ingredient_unit_changes.changed_by`, `stock_movements.actor_id` 추가, 이력 화면에 "처리자" 열 |
| `schema.sql`이 ALTER를 덧붙인 형태 | 모든 테이블을 최종 형태의 `CREATE TABLE` 하나로 다시 작성 |
| 보관 위치가 이름 문자열이라 등록되지 않은 위치도 저장됨 | `inventory_lots.location_id` → `storage_locations(id)` FK |
| 총재고와 로트 합계 불일치가 저장됨 | COMMIT 시점에 검사하는 지연 제약 트리거로 DB가 거부 |
| 입고 요청에 중복 방지 키가 없음 | 입고도 `Idempotency-Key` 필수, `inventory_lots.request_key` UNIQUE |
| CTE를 쓴 분석 질의가 없음 | `GET /api/reports/ingredient-analysis`(소진 속도·폐기율·남은 일수), `sql/analysis_queries.sql`(재귀 CTE 포함 3개) |
| 인덱스 비교가 질의 1개뿐 | `sql/bench_explain.sql`에서 질의 3개(기간 페이지, 재료별 이력, FIFO 로트 선택) 비교 |
| 비전공자용 사용자 정의 부족 | `docs/FreshStock_user-scenario.md` "쉽게 설명하면"에 직원·사장 역할표 추가 |
| (추가 요청) 사용자마다 다른 재고 | 재료·보관 위치·로트에 `owner_id`, 복합 FK로 다른 계정 데이터 참조 차단, 모든 API를 로그인 계정 기준으로 필터 |

이미 운영 중인 DB는 백업 후 `sql/migrations/per_user_inventory_migration.sql`을 한 번 실행합니다. 기존 재고는 가장 먼저 만든 관리자 계정의 소유가 됩니다.

- 공개 웹사이트: https://freshstock-ingredients-app.web.app
- API: https://freshstock-api.onrender.com

<a id="demo-video"></a>

## 시연 동영상

[FreshStock 시연 동영상 (자막 포함, 3분 54초)](https://youtu.be/FS1VmVfeCOI)

## 저장소 구성

| 자료 | 위치 |
|---|---|
| 최종 보고서 | `docs/FreshStock_report.pdf`, 원본 `docs/FreshStock_report.tex` |
| 사용자 시나리오 | `docs/FreshStock_user-scenario.md` |
| ERD | `docs/FreshStock_erd.pdf` |
| 요구사항·기능·함수·질의·테스트 명세, 데이터 사전 | `docs/FreshStock_spec.xlsx` |
| 검증 기록, 상세 시연 절차 | `docs/verification.md`, `docs/demo.md` |
| 스키마, 초기 데이터 | `sql/schema.sql`, `sql/seed.sql` |
| CTE 분석 질의, 인덱스 실행 계획 비교 | `sql/analysis_queries.sql`, `sql/bench_explain.sql` |
| 소스코드 (안내의 `src/`에 해당) | `backend/` (FastAPI, `requirements.txt`), `frontend/` (React, `package.json`) |
| 시연 스크립트 | `scripts/` |
| 발표자료 | `slides/` (PDF, PPTX) |
| 접속 정보 형식 | `.env.example` |

`sql/migrations/`는 이미 운영 중이던 DB를 바꿀 때 쓴 기록입니다. 새 DB에는 `sql/schema.sql`만 실행하면 됩니다.

## 실행 환경

- PostgreSQL 16
- 백엔드: Python 3.12, FastAPI 0.115.12, psycopg 3.2.9
- 프런트엔드: JavaScript, Node.js 20, React 18.3.1, Vite 5.4.19

## 실행 절차

### 방법 A. Docker (권장)

Docker Desktop과 Python 3이 필요합니다. 저장소 폴더에서 차례로 실행합니다.

```powershell
python scripts/make_env.py
docker compose up --build
```

1. **접속 정보 설정**: 첫 명령이 무작위 비밀번호가 든 `.env`를 만들고 **관리자 등록 코드**를 보여 줍니다. `.env`는 git에 올라가지 않습니다.
2. **스키마 생성 → 초기 데이터 입력**: DB가 비어 있으면 PostgreSQL 컨테이너가 `sql/schema.sql`, `sql/seed.sql`을 순서대로 자동 실행합니다.
3. **프로그램 실행**: http://localhost:5173 을 엽니다. API 문서는 http://localhost:8000/docs 입니다.

처음부터 다시 만들려면 아래 명령을 실행합니다. 로컬 DB 데이터가 모두 지워집니다. 이전 버전을 Docker로 실행한 적이 있어도 DB 비밀번호가 달라졌으므로 한 번 실행해야 합니다.

```powershell
docker compose down -v
docker compose up --build
```

### 방법 B. 이미 있는 PostgreSQL 16 사용

`아이디`, `비밀번호`, `호스트`, `포트`, `DB이름`을 자신의 값으로 바꿉니다. 빈 DB에서 실행하세요.

1. 스키마 생성과 초기 데이터 입력 (비밀번호는 실행 중에 입력)

```powershell
psql -h 호스트 -p 포트 -U 아이디 -d DB이름 -v ON_ERROR_STOP=1 -f sql/schema.sql
psql -h 호스트 -p 포트 -U 아이디 -d DB이름 -v ON_ERROR_STOP=1 -f sql/seed.sql
```

2. 접속 정보 설정 후 백엔드 실행

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
$env:DATABASE_URL="postgresql://아이디:비밀번호@호스트:포트/DB이름"
$env:AUTH_SIGNING_SECRET="32자 이상의 임의 문자열"
$env:AUTH_ADMIN_CODE="16자 이상의 관리자 등록 코드"
.venv\Scripts\python -m uvicorn fresh_main:app --port 8000
```

3. 다른 터미널에서 프런트엔드 실행 후 http://localhost:5173 접속

```powershell
cd frontend
npm install
npm run dev
```

## 시연 상황별 실행 방법

초기 데이터에 시연 계정 `demo_staff`(재고 담당자, 식재료 8종)와 `demo_owner`(관리자, 식재료 3종)가 들어 있으며 비밀번호는 둘 다 `freshstock-demo-2026`입니다(로컬 시연 전용). 두 계정의 재고는 서로 보이지 않습니다. 시연 스크립트는 실행 중에 비밀번호를 묻습니다. 초기 데이터 상태에서 아래 순서대로 실행하면 적힌 수량이 나옵니다.

### 1. 정상 실행과 결과 검증

1. **재고·입고**에서 상추 300g을 7일 뒤 유통기한, 야채칸으로 입고합니다. 1,500g → 1,800g
2. **재고 출고**에서 상추 200g을 유통기한순(FEFO)으로 출고합니다. 1,800g → 1,600g
3. **재고 변동·통계**에서 입고 +300, 출고 -200을 확인하고 정합성 검사가 불일치 0건인지 봅니다.

### 2. 동시 트랜잭션

```powershell
python scripts/demo_concurrent_usage.py --user demo_staff
```

200g 재고에 150g 출고 2건을 동시에 보냅니다. 1건은 201, 1건은 409이고 최종 재고는 50g입니다.

### 3. 잘못된 입력

웹 화면에서 아래를 입력하면 거부되고 재고는 바뀌지 않습니다.

| 입력 | 결과 |
|---|---|
| 입고 수량 0 또는 음수 | 입력 거부 (API 422) |
| 지난 유통기한으로 입고 | 거부 (API 422) |
| 이미 있는 이름 `상추`로 재료 등록 | 409 |
| 사용 가능 재고보다 많은 출고 | 거부 (API 409) |

API와 DB 제약조건까지 한 번에 확인하는 자동 테스트는 아래 [자동 테스트](#자동-테스트)에 있습니다.

### 4. 실행 중 중단과 롤백

```powershell
python scripts/demo_rollback.py --user demo_staff
```

양파 1,000g을 차감하고 COMMIT하지 않은 DB 세션을 강제로 종료합니다. 1,000g 차감은 롤백되고 기다리던 500g 출고만 반영되어 1,800g → 1,300g이 됩니다. 손으로 단계별로 실행하는 방법은 `docs/demo.md`에 있습니다.

### 5. 인덱스 실행 계획 비교

```powershell
docker compose cp sql/bench_explain.sql db:/tmp/bench_explain.sql
docker compose exec db psql -U freshstock -d freshstock -P pager=off -f /tmp/bench_explain.sql
```

시험용 로트 30,000건과 이력 30,000건을 넣고 질의 3개(기간별 최신 변동, 재료 1개의 기간 이력, FIFO 로트 선택)를 인덱스 없이/있이 `EXPLAIN ANALYZE`한 뒤 시험 데이터를 지웁니다.

### 6. CTE 분석 질의

```powershell
docker compose cp sql/analysis_queries.sql db:/tmp/analysis_queries.sql
docker compose exec db psql -U freshstock -d freshstock -P pager=off -v owner=demo_staff -f /tmp/analysis_queries.sql
```

재료별 소진 속도·폐기율·남은 일수, 최근 7일 일별 재고 추이(재귀 CTE), 처리자별 작업량을 계산합니다. 첫 번째 질의는 API `GET /api/reports/ingredient-analysis`로도 제공합니다.

## 자동 테스트

**주의: 테스트는 지정한 DB의 public 스키마를 지우고 다시 만듭니다. 반드시 별도 테스트 DB를 사용하세요.** 방법 A로 실행 중일 때 저장소 폴더에서 실행합니다.

```powershell
docker compose exec db psql -U freshstock -c "CREATE DATABASE fresh_test"
$pw = (Select-String -Path .env -Pattern '^POSTGRES_PASSWORD=(.+)$').Matches[0].Groups[1].Value
$env:TEST_DATABASE_URL = "postgresql://freshstock:$pw@localhost:5432/fresh_test"
cd backend
python -m pip install -r requirements.txt
python -m pytest tests/test_fresh.py -q
```

2026-12-29 변경으로 예약 테스트 6개를 지우고 사용자 분리·입고 멱등성·동시 입고·처리자 기록·CTE 분석·알림 테스트 6개를 넣어 26개입니다. 변경 전 결과는 `docs/verification.md`에 있습니다.

## 배포

프런트엔드를 빌드할 때 `VITE_API_URL=https://freshstock-api.onrender.com`으로 설정하고, `firebase deploy --only hosting --config firebase.new.json --project freshstock-ingredients-app`을 실행합니다. 무료 서버는 장시간 사용하지 않으면 잠들어 첫 응답이 늦어질 수 있습니다. 개별 계정으로 로그인하며 가상 데이터로 시연합니다. 같은 코드를 학교 실습 서버(http://203.252.136.17:60101)에도 배포했으며, DB 접속 정보는 서버의 `.env`에만 둡니다.

## 계정 로그인과 역할

사용자는 아이디와 12자 이상 비밀번호로 계정을 만들고 로그인합니다. 비밀번호는 PBKDF2-HMAC-SHA256과 사용자별 무작위 salt로 해시하여 PostgreSQL `app_users`에 저장합니다. 가입 시 재고 담당자를 선택할 수 있으며 관리자 계정은 서버 환경변수 `AUTH_ADMIN_CODE`(16자 이상)와 일치하는 등록 코드를 입력해야 합니다. 기존 `AUTH_SIGNING_SECRET`(32자 이상)은 로그인 토큰 서명에 사용합니다. 값은 소스나 채팅에 게시하지 마세요.

보호 API는 토큰 서명·만료를 확인하고 DB에서 현재 계정 상태와 역할을 다시 조회합니다. 관리자 전용 작업은 서버에서 확인합니다. 인증은 자체 구현한 교육용 기능이며 비밀번호 재설정, MFA, 관리자의 계정 관리, 분산 환경의 로그인 제한 및 발급된 토큰의 즉시 폐기는 구현하지 않았습니다. 로그아웃은 브라우저 토큰을 삭제하고 토큰은 1시간 후 만료됩니다.

기존 DB에 적용할 때는 `sql/migrations/user_accounts_migration.sql`을 한 번 실행합니다. Supabase 공개 Data API 역할에는 계정 테이블 접근 권한을 부여하지 않습니다. 로컬 테스트는 격리된 테스트 DB를 사용합니다.

## 재고 변동 검색과 통계

재고 변동·통계 화면에서 기간, 식재료, 변동 유형, 정렬 순서를 선택해 이력과 페이지별 결과를 확인합니다. 합계는 재료·기록 당시 단위·변동 유형별로 구분됩니다. 기존 DB에는 백업 후 `sql/migrations/report_index_migration.sql`을 적용하면 기간별 최신 이력 조회를 위한 인덱스가 추가됩니다.
## 첫 화면 AI 검색

Render 백엔드에 `GEMINI_API_KEY`를 비공개 환경 변수로 설정합니다. 선택 사항인 `GEMINI_MODEL`의 기본값은 `gemini-3.5-flash-lite`입니다. API 키는 프런트엔드의 `VITE_` 변수나 소스 코드에 넣지 않습니다. 검색어와 등록된 재료·보관 위치 이름이 Google Gemini로 전송되며, 재고 수량은 DB에서 조회합니다. AI 응답은 등록된 재료와 위치로 검증합니다. 키가 없거나 호출에 실패하면 화면에서 일반 문자열 검색으로 전환합니다. 공개 서비스의 무인 요청에는 인스턴스별 요청 제한이 적용되지만 완전한 남용 방지는 아니므로 Google 측 사용량과 예산을 별도로 확인하세요.
