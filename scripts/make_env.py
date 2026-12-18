"""로컬 실행용 .env 생성 스크립트 (표준 라이브러리만 사용).

사용법: python scripts/make_env.py
무작위 DB 비밀번호·토큰 서명키·관리자 등록 코드를 만들어 저장소 루트의 .env에 저장한다.
이미 .env가 있으면 덮어쓰지 않는다. .env는 .gitignore에 있어 저장소에 올라가지 않는다.
"""
import secrets
from pathlib import Path

path = Path(__file__).resolve().parents[1] / '.env'
code = secrets.token_hex(8)
try:
    with path.open('x', encoding='utf-8', newline='\n') as f:
        f.write(f'POSTGRES_PASSWORD={secrets.token_hex(16)}\n'
                f'AUTH_SIGNING_SECRET={secrets.token_hex(32)}\n'
                f'AUTH_ADMIN_CODE={code}\n'
                'GEMINI_API_KEY=\n')
except FileExistsError:
    raise SystemExit('.env가 이미 있어 그대로 둡니다. 관리자 등록 코드는 .env의 AUTH_ADMIN_CODE 값입니다.')
print(f'.env를 만들었습니다. 관리자 등록 코드: {code}')
