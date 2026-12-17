# FreshStock — 식재료 재고 관리 시스템

식재료 입고, 보관 위치, 유통기한, 로트별 재고와 사용 이력을 관리하는 React + Vite / FastAPI / PostgreSQL 프로젝트입니다. FIFO·FEFO를 선택해 재고를 차감하고, 사용 취소 시 원래 로트에 복구합니다. 유통기한 경과 로트는 서버가 실행되는 동안 자동으로 폐기합니다.

공개 웹사이트: https://freshstock-ingredients-app.web.app
API: https://freshstock-api.onrender.com

## 제출 자료

| 구분 | 파일 |
|---|---|
| 사용자 시나리오·시스템 구조 | `docs/FreshStock_user-scenario.md` |
| ERD | `docs/FreshStock_erd.pdf` |
| 요구사항·기능·질의·테스트 명세, 데이터 사전 | `docs/FreshStock_spec.xlsx` |
| 검증 보고서·시연 절차 | `docs/verification.md`, `docs/demo.md` |
| 발표자료 (시연 영상 포함) | `docs/presentation/FreshStock_발표자료.pptx` |
| 발표자료 쉬운 버전 (식당 사용자 눈높이, 시연 영상 포함) | `docs/presentation/FreshStock_발표자료_쉬운버전.pptx` |

## 로컬 실행

1. Docker Desktop을 실행합니다.
2. (선택) `.env.example`을 `.env`로 복사해 `AUTH_SIGNING_SECRET`, `AUTH_ADMIN_CODE`, `GEMINI_API_KEY`를 바꿉니다. `.env`가 없으면 `docker-compose.yml`의 로컬 시연용 기본값을 사용합니다. 기본 관리자 등록 코드는 `local-admin-code-2026`입니다.
3. 이 폴더에서 `docker compose up --build`를 실행하고 http://localhost:5173 을 엽니다.
4. 회원가입 화면에서 재고 담당자 계정과(코드 없이) 관리자 계정을(관리자 등록 코드 입력) 만들고 로그인합니다.

빈 `freshstock` 볼륨으로 처음 시작하면 PostgreSQL이 `db/fresh_schema.sql`(스키마)과 `db/fresh_seed.sql`(시연용 초기 데이터)을 순서대로 실행합니다. 초기 데이터에는 식재료 8종, 입고 로트 12개, 출고 7건(취소 1건 포함), 실사 1건이 들어 있으며, 날짜가 실행 시각 기준이라 당일 만료·임박·이미 만료(화면을 열면 자동 폐기)·부족 재고가 항상 함께 보입니다. 스키마와 초기 데이터를 처음부터 다시 만들려면 `docker compose down -v` 후 다시 `docker compose up --build`를 실행합니다. 종료는 `docker compose down`입니다. 비밀번호와 코드는 로컬 개발 전용이며 외부에 노출하지 마세요.

인덱스 실행 계획 비교는 `docker compose cp db/bench_explain.sql db:/tmp/bench_explain.sql` 후 `docker compose exec db psql -U freshstock -d freshstock -P pager=off -f /tmp/bench_explain.sql`로 실행합니다 (PowerShell·bash 공통, `-P pager=off`는 결과가 페이지 넘김 화면에서 멈추지 않게 합니다). 시험용 변동 이력 30,000건을 넣고 같은 조회를 인덱스 없이/있이 `EXPLAIN ANALYZE`한 뒤 시험 데이터를 삭제합니다.

API 문서는 http://localhost:8000/docs 에서 확인합니다. 공개 서버는 Render 환경 변수 `DATABASE_URL`에 Supabase PostgreSQL 연결 정보를 보관합니다.

## 배포

프런트엔드를 빌드할 때 `VITE_API_URL=https://freshstock-api.onrender.com`으로 설정하고, `firebase deploy --only hosting --config firebase.new.json --project freshstock-ingredients-app`을 실행합니다. 무료 서버는 장시간 사용하지 않으면 잠들어 첫 응답이 늦어질 수 있습니다. 개별 계정으로 로그인하며 가상 데이터로 시연합니다. 같은 코드를 학교 실습 서버(http://203.252.136.17:60101)에도 배포했으며, DB 접속 정보는 서버의 `.env`에만 둡니다.

## 데이터 일관성 검증

재료와 로트를 트랜잭션에서 잠가 동시 요청의 재고 중복 차감을 방지합니다. 요청 식별자로 재시도 중복을 막고, 취소 시 기존 로트별 사용량을 한 번만 복구합니다. 로컬에서 별도 테스트 DB에 `TEST_DATABASE_URL`을 지정하고 `backend` 폴더에서 `python -m pytest tests/test_fresh.py -q`를 실행하세요. 이 테스트는 지정된 DB의 public 스키마를 초기화하므로 운영 DB를 절대 사용하지 마세요. Docker 실행 중이라면 `docker compose exec db psql -U freshstock -c "CREATE DATABASE fresh_test"`로 테스트 DB를 만든 뒤 `TEST_DATABASE_URL=postgresql://freshstock:freshstock_local@localhost:5432/fresh_test`를 사용하면 됩니다.

## 계정 로그인과 역할

사용자는 아이디와 12자 이상 비밀번호로 계정을 만들고 로그인합니다. 비밀번호는 PBKDF2-HMAC-SHA256과 사용자별 무작위 salt로 해시하여 PostgreSQL `app_users`에 저장합니다. 가입 시 재고 담당자를 선택할 수 있으며 관리자 계정은 서버 환경변수 `AUTH_ADMIN_CODE`(16자 이상)와 일치하는 등록 코드를 입력해야 합니다. 기존 `AUTH_SIGNING_SECRET`(32자 이상)은 로그인 토큰 서명에 사용합니다. 값은 소스나 채팅에 게시하지 마세요.

보호 API는 토큰 서명·만료를 확인하고 DB에서 현재 계정 상태와 역할을 다시 조회합니다. 관리자 전용 작업은 서버에서 확인합니다. 인증은 자체 구현한 교육용 기능이며 비밀번호 재설정, MFA, 관리자의 계정 관리, 분산 환경의 로그인 제한 및 발급된 토큰의 즉시 폐기는 구현하지 않았습니다. 로그아웃은 브라우저 토큰을 삭제하고 토큰은 1시간 후 만료됩니다.

기존 DB에 적용할 때는 `db/user_accounts_migration.sql`을 한 번 실행합니다. Supabase 공개 Data API 역할에는 계정 테이블 접근 권한을 부여하지 않습니다. 로컬 테스트는 격리된 테스트 DB를 사용합니다.

## 재고 변동 검색과 통계

재고 변동·통계 화면에서 기간, 식재료, 변동 유형, 정렬 순서를 선택해 이력과 페이지별 결과를 확인합니다. 합계는 재료·기록 당시 단위·변동 유형별로 구분됩니다. 기존 DB에는 백업 후 `db/report_index_migration.sql`을 적용하면 기간별 최신 이력 조회를 위한 인덱스가 추가됩니다. 과거 예약 API와 테이블은 호환 목적으로 남아 있지만 웹의 예약 화면은 제거되어 있습니다.

## 첫 화면 AI 검색

Render 백엔드에 `GEMINI_API_KEY`를 비공개 환경 변수로 설정합니다. 선택 사항인 `GEMINI_MODEL`의 기본값은 `gemini-3.5-flash-lite`입니다. API 키는 프런트엔드의 `VITE_` 변수나 소스 코드에 넣지 않습니다. 검색어와 등록된 재료·보관 위치 이름이 Google Gemini로 전송되며, 재고 수량은 DB에서 조회합니다. AI 응답은 등록된 재료와 위치로 검증합니다. 키가 없거나 호출에 실패하면 화면에서 일반 문자열 검색으로 전환합니다. 공개 서비스의 무인 요청에는 인스턴스별 요청 제한이 적용되지만 완전한 남용 방지는 아니므로 Google 측 사용량과 예산을 별도로 확인하세요.
