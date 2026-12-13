# FreshStock — 식재료 재고 관리 시스템

식재료 입고, 보관 위치, 유통기한, 로트별 재고와 사용 이력을 관리하는 React + Vite / FastAPI / PostgreSQL 프로젝트입니다. FIFO·FEFO를 선택해 재고를 차감하고, 사용 취소 시 원래 로트에 복구합니다. 유통기한 경과 로트는 서버가 실행되는 동안 자동으로 폐기합니다.

공개 웹사이트: https://freshstock-ingredients-app.web.app
API: https://freshstock-api.onrender.com

## 로컬 실행

Docker Desktop을 실행한 뒤 이 폴더에서 `docker compose up --build`를 실행하고 http://localhost:5173 을 엽니다. 새 `freshstock` Docker 볼륨은 빈 데이터베이스로 시작합니다. 관리 화면에서 식재료를 등록하고 재고 화면에서 입고하세요. 종료는 `docker compose down`입니다. 비밀번호는 로컬 개발 전용이며 외부에 노출하지 마세요.

새 데이터베이스의 구조는 `db/fresh_schema.sql`, 빈 초기 데이터는 `db/fresh_seed.sql`입니다. API 문서는 http://localhost:8000/docs 에서 확인합니다. 공개 서버는 Render 환경 변수 `DATABASE_URL`에 Supabase PostgreSQL 연결 정보를 보관합니다.

## 배포

프런트엔드를 빌드할 때 `VITE_API_URL=https://freshstock-api.onrender.com`으로 설정하고, `firebase deploy --only hosting --config firebase.new.json --project freshstock-ingredients-app`을 실행합니다. 무료 서버는 장시간 사용하지 않으면 잠들어 첫 응답이 늦어질 수 있습니다. 로그인과 관리자 권한 분리가 없으므로 시연용 가상 데이터만 사용하세요.

## 데이터 일관성 검증

재료와 로트를 트랜잭션에서 잠가 동시 요청의 재고 중복 차감을 방지합니다. 요청 식별자로 재시도 중복을 막고, 취소 시 기존 로트별 사용량을 한 번만 복구합니다. 로컬에서 별도 테스트 DB에 `TEST_DATABASE_URL`을 지정하고 `backend` 폴더에서 `python -m pytest tests/test_fresh.py -q`를 실행하세요. 이 테스트는 지정된 DB의 public 스키마를 초기화하므로 운영 DB를 절대 사용하지 마세요.

## 시간대별 식재료 예약

예약 화면의 시간대 관리에서 시작·종료 시각과 최대 예약 건수를 설정합니다. 겹치는 시간대는 등록할 수 없으며, 정원은 이미 확정된 예약 건수보다 작게 줄일 수 없습니다. 예약 한 건은 식재료 수량과 관계없이 정원 한 건을 사용합니다. 수령일에도 유효한 로트만 FIFO 또는 FEFO로 차감합니다. 예약 확정, 로트별 차감, 정원 증가를 하나의 트랜잭션으로 처리합니다. 수령 시작 전 취소하면 차감된 로트와 정원을 복구하며, 복구 시 이미 만료된 수량은 폐기 이력으로 기록합니다. 과거 시작 시간의 예약은 취소할 수 없습니다.

기존 설치에는 백업 후 `db/migration_reservations.sql`을 한 번 실행합니다. 신규 설치는 `db/fresh_schema.sql`에 예약 테이블이 포함됩니다.

## 첫 화면 AI 검색

Render 백엔드에 `GEMINI_API_KEY`를 비공개 환경 변수로 설정합니다. 선택 사항인 `GEMINI_MODEL`의 기본값은 `gemini-3.5-flash-lite`입니다. API 키는 프런트엔드의 `VITE_` 변수나 소스 코드에 넣지 않습니다. 검색어와 등록된 재료·보관 위치 이름이 Google Gemini로 전송되며, 재고 수량은 DB에서 조회합니다. AI 응답은 등록된 재료와 위치로 검증합니다. 키가 없거나 호출에 실패하면 화면에서 일반 문자열 검색으로 전환합니다. 공개 서비스의 무인 요청에는 인스턴스별 요청 제한이 적용되지만 완전한 남용 방지는 아니므로 Google 측 사용량과 예산을 별도로 확인하세요.
