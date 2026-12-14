# FreshStock — 식재료 재고 관리 시스템

식재료 입고, 보관 위치, 유통기한, 로트별 재고와 사용 이력을 관리하는 React + Vite / FastAPI / PostgreSQL 프로젝트입니다. FIFO·FEFO를 선택해 재고를 차감하고, 사용 취소 시 원래 로트에 복구합니다. 유통기한 경과 로트는 서버가 실행되는 동안 자동으로 폐기합니다.

공개 웹사이트: https://freshstock-ingredients-app.web.app
API: https://freshstock-api.onrender.com

## 로컬 실행

Docker Desktop을 실행한 뒤 이 폴더에서 `docker compose up --build`를 실행하고 http://localhost:5173 을 엽니다. 새 `freshstock` Docker 볼륨은 빈 데이터베이스로 시작합니다. 관리 화면에서 식재료를 등록하고 재고 화면에서 입고하세요. 종료는 `docker compose down`입니다. 비밀번호는 로컬 개발 전용이며 외부에 노출하지 마세요.

새 데이터베이스의 구조는 `db/fresh_schema.sql`, 빈 초기 데이터는 `db/fresh_seed.sql`입니다. API 문서는 http://localhost:8000/docs 에서 확인합니다. 공개 서버는 Render 환경 변수 `DATABASE_URL`에 Supabase PostgreSQL 연결 정보를 보관합니다.

## 배포

프런트엔드를 빌드할 때 `VITE_API_URL=https://freshstock-api.onrender.com`으로 설정하고, `firebase deploy --only hosting --config firebase.new.json --project freshstock-ingredients-app`을 실행합니다. 무료 서버는 장시간 사용하지 않으면 잠들어 첫 응답이 늦어질 수 있습니다. 로그인은 시연용 역할 선택이므로 가상 데이터만 사용하세요.

## 데이터 일관성 검증

재료와 로트를 트랜잭션에서 잠가 동시 요청의 재고 중복 차감을 방지합니다. 요청 식별자로 재시도 중복을 막고, 취소 시 기존 로트별 사용량을 한 번만 복구합니다. 로컬에서 별도 테스트 DB에 `TEST_DATABASE_URL`을 지정하고 `backend` 폴더에서 `python -m pytest tests/test_fresh.py -q`를 실행하세요. 이 테스트는 지정된 DB의 public 스키마를 초기화하므로 운영 DB를 절대 사용하지 마세요.

## 시연용 로그인과 역할

백엔드 환경변수 `AUTH_DEMO_PASSWORD`(12자 이상)와 `AUTH_SIGNING_SECRET`(서로 다른 무작위 문자열, 32자 이상)을 설정해야 로그인할 수 있습니다. 공유 시연 비밀번호를 알고 있으면 로그인 화면에서 관리자 또는 재고 담당자를 자유롭게 선택할 수 있습니다. 서버는 선택된 역할에 따라 삭제·복구·단위 변경을 제한하지만, 누구나 관리자로 다시 로그인할 수 있으므로 실제 사용자 인증이나 안전한 권한 분리가 아닙니다. 비밀번호는 DB 해시가 아닌 서버 환경변수의 비밀값입니다. 실제 운영이나 비밀번호 해시 평가를 위해서는 개별 계정, 안전한 비밀번호 해시 및 서버 측 권한 관리가 필요합니다. 로그아웃은 이 브라우저의 토큰을 제거하며 발급된 토큰의 서버 측 즉시 무효화는 지원하지 않습니다. 토큰은 1시간 후 만료됩니다.

재고 변동·통계 화면의 정합성 검사에서는 삭제한 재료를 포함해 재료 총 재고와 모든 로트의 잔량 합계를 비교합니다. 검사는 수량을 변경하거나 오류를 자동 수정하지 않습니다.

## 재고 변동 검색과 통계

재고 변동·통계 화면에서 기간, 식재료, 변동 유형, 정렬 순서를 선택해 이력과 페이지별 결과를 확인합니다. 합계는 재료·기록 당시 단위·변동 유형별로 구분됩니다. 기존 DB에는 백업 후 `db/report_index_migration.sql`을 적용하면 기간별 최신 이력 조회를 위한 인덱스가 추가됩니다. 과거 예약 API와 테이블은 호환 목적으로 남아 있지만 웹의 예약 화면은 제거되어 있습니다.

## 첫 화면 AI 검색

Render 백엔드에 `GEMINI_API_KEY`를 비공개 환경 변수로 설정합니다. 선택 사항인 `GEMINI_MODEL`의 기본값은 `gemini-3.5-flash-lite`입니다. API 키는 프런트엔드의 `VITE_` 변수나 소스 코드에 넣지 않습니다. 검색어와 등록된 재료·보관 위치 이름이 Google Gemini로 전송되며, 재고 수량은 DB에서 조회합니다. AI 응답은 등록된 재료와 위치로 검증합니다. 키가 없거나 호출에 실패하면 화면에서 일반 문자열 검색으로 전환합니다. 공개 서비스의 무인 요청에는 인스턴스별 요청 제한이 적용되지만 완전한 남용 방지는 아니므로 Google 측 사용량과 예산을 별도로 확인하세요.
