# StudyFlow AI

시간표 기반 강의 자료 자동 정리 서비스.
Notion 계정으로 로그인해 시간표를 등록하고 PDF 강의 자료를 올리면, **Local LLM(Ollama)** 이 요약·정리해 내 Notion의 과목별 페이지에 학습 노트로 저장합니다.

```text
Notion 로그인 → 시간표 등록 → 과목 생성 → PDF 업로드 → 텍스트 추출 → AI 요약 → 미리보기 → Notion 저장
```

- **비용·보안**: 유료 AI API를 쓰지 않으며, 강의 자료가 외부 AI 서비스로 전송되지 않습니다.
- **다중 사용자**: Notion OAuth로 사용자를 식별하고, 모든 데이터를 사용자별로 분리합니다.

## 주요 기능

| 영역 | 기능 |
|---|---|
| 로그인 | Notion OAuth 2.0, 세션 쿠키, 사용자별 access token 암호화 저장 |
| 시간표·과목 | 시간표 등록·수정·삭제, 같은 과목 자동 통합, 과목 이름 변경, 과목 삭제(자료를 다른 과목으로 이동 또는 함께 삭제) |
| 업로드·추출 | PDF 업로드(형식·용량·쪽 수·스캔본·암호 검사), 쪽 단위 텍스트 추출, 시간 제한, 다시 추출 |
| AI 요약 | 전체 요약 / 목차별 핵심 / 주요 용어, 긴 문서는 조각 요약 후 합치기, 진행률(%), 요약 중지, 다시 요약 |
| 상태 관리 | 업로드됨 → 추출 중 → 추출 완료 → 요약 중 → 요약 완료 / 실패, 서버 재시작 시 중단된 작업 복구, 처리 중 삭제 차단 |
| Notion 저장 | 부모 페이지 선택, `부모 → 과목 → 노트` 구조 생성, 재저장 시 같은 노트 갱신, 긴 내용 자동 분할 |
| 노트 형식 | 경고·요약 콜아웃, 목차, 토글(목차별 핵심), 용어 표, 복습 체크리스트, 표 원문 병기 |

## 기술 스택

| 구분 | 기술 |
|---|---|
| Backend | Python 3.12, FastAPI, SQLAlchemy 2, SQLite |
| Frontend | React, TypeScript, Vite |
| 인증·보안 | Notion OAuth 2.0, Starlette SessionMiddleware, cryptography(Fernet) |
| 문서 처리 | poppler (`pdftotext`, `pdfinfo`) |
| AI | Ollama + Qwen2.5 (기본 `qwen2.5:3b`) |
| 외부 API | Notion API |
| 실행 | Docker Compose |
| 테스트 | pytest, httpx MockTransport |

## 프로젝트 구조

```text
studyflow-ai/
├── docker-compose.yml        # app + frontend + ollama
├── .env.example              # 환경변수 예시
├── backend/
│   ├── Dockerfile            # poppler-utils 설치 포함
│   ├── requirements.txt
│   ├── requirements-dev.txt  # 테스트용
│   ├── pytest.ini
│   ├── tests/
│   └── app/
│       ├── main.py           # 앱 시작, 미들웨어, 라우터 등록, 시작 시 중단 작업 복구
│       ├── core/             # 환경변수, DB 연결, 토큰 암호화
│       ├── auth/             # Notion OAuth 로그인·세션
│       ├── subjects/         # 시간표·과목, 이름 변경·삭제(manage.py)
│       ├── documents/        # 업로드·텍스트 추출(extractor.py)
│       ├── summaries/        # 분할·프롬프트·Ollama 호출(ollama.py)·진행률·중지
│       └── notion/           # Notion 클라이언트(client.py)·블록 변환(blocks.py)·저장
└── frontend/                 # Vite + React + TypeScript
    └── src/                  # App, LoginPage, TimetablePage, DocumentsPage, NotionPage ...
```

각 도메인은 `router.py`(요청) / `service.py`(로직) / `models.py`(테이블)로 나뉘며, **도메인 간 호출은 service를 통해서만** 합니다. 외부 의존(PDF 추출, LLM, Notion)은 각각 한 파일에 격리했습니다.

## 시작하기

### 1. 준비물

- Docker, Docker Compose
- Notion 계정
- 메모리 여유(모델 크기에 따라 다름). GPU가 없으면 CPU로 동작하며 요약이 느립니다.

### 2. Notion 통합(Integration) 만들기

1. [Notion 개발자 포털](https://www.notion.so/profile/integrations)에서 새 통합을 만들고 유형을 **Public**으로 설정합니다. (Internal은 OAuth를 쓸 수 없습니다.)
2. **Redirect URI**에 아래 값을 등록합니다. `.env`의 `NOTION_REDIRECT_URI`와 한 글자도 다르면 안 됩니다.
   ```text
   http://localhost:5173/api/auth/notion/callback
   ```
3. Capabilities에서 콘텐츠 **읽기·삽입·업데이트** 권한을 켭니다.
4. Secrets 탭에서 **OAuth client ID**와 **OAuth client secret**을 확인합니다. (Internal Integration Secret과는 다른 값입니다.)

### 3. 환경변수 설정

```bash
cp .env.example .env
```

`.env`를 열어 값을 채웁니다.

| 변수 | 설명 |
|---|---|
| `NOTION_CLIENT_ID` | 통합의 OAuth client ID |
| `NOTION_CLIENT_SECRET` | 통합의 OAuth client secret |
| `NOTION_REDIRECT_URI` | 통합에 등록한 Redirect URI와 동일하게 |
| `FRONTEND_URL` | 기본 `http://localhost:5173` |
| `SESSION_SECRET` | 세션 서명 키 |
| `TOKEN_ENCRYPTION_KEY` | 사용자 토큰 암호화 키(Fernet) |
| `OLLAMA_BASE_URL` | 기본 `http://ollama:11434` |
| `OLLAMA_MODEL` | 기본 `qwen2.5:3b` |

키 생성:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"                        # SESSION_SECRET
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"  # TOKEN_ENCRYPTION_KEY
```

선택 설정(없으면 기본값):

| 변수 | 기본값 | 설명 |
|---|---|---|
| `MAX_UPLOAD_MB` | 20 | 업로드 최대 용량 |
| `MAX_PAGES` | 100 | 최대 쪽 수 |
| `MIN_TEXT_CHARS` | 50 | 이보다 적으면 스캔본으로 판단 |
| `EXTRACT_TIMEOUT` | 120 | 추출 제한 시간(초) |
| `CHUNK_CHARS` | 6000 | 요약 조각 크기(글자). 작을수록 호출 횟수 증가 |
| `OLLAMA_TIMEOUT` | 600 | Ollama 응답 제한 시간(초) |
| `COOKIE_SECURE` | false | HTTPS 배포 시 true |

### 4. 실행

```bash
docker compose up --build
```

처음 한 번은 Ollama 모델을 받아야 합니다. 모델은 볼륨에 저장되어 컨테이너를 지워도 유지됩니다.

```bash
docker compose exec ollama ollama pull qwen2.5:3b
```

| 주소 | 용도 |
|---|---|
| http://localhost:5173 | 웹 화면 |
| http://localhost:8000/docs | API 문서(Swagger). 로그인 쿠키가 필요한 API는 화면에서 로그인한 뒤 사용 |

### 5. 사용 방법

1. **Notion으로 로그인**하고, 접근을 허용할 페이지를 선택합니다. (공유한 페이지만 사용할 수 있습니다.)
2. **Notion 탭**에서 노트를 저장할 **부모 페이지**를 선택합니다.
3. **시간표 탭**에서 과목·요일·시간을 등록합니다. 같은 과목은 하나로 합쳐집니다.
4. **강의 자료 탭**에서 과목을 고르고 PDF를 업로드합니다. 상태가 `추출 완료`가 되면 "요약하기"를 누릅니다.
5. "요약 보기"로 결과를 확인하고 "Notion에 저장"을 누릅니다.

## 테스트

테스트는 임시 DB를 사용하며, Notion과 Ollama는 가짜로 대체합니다. 실제 계정이나 개발용 DB를 건드리지 않습니다.

```bash
docker compose run --rm app sh -c "pip install -q -r requirements-dev.txt && pytest -v"
```

> 테스트 파일을 자주 고친다면 `docker-compose.yml`의 `app` 볼륨에 `./backend/tests:/app/tests`, `./backend/pytest.ini:/app/pytest.ini`를 추가하면 다시 빌드하지 않아도 됩니다.

| 테스트 | 내용 |
|---|---|
| `test_auth` | 로그인 흐름, state 검증, 토큰 암호화 저장, 로그아웃 |
| `test_subjects` | 시간표 CRUD, 과목 중복 방지, 사용자별 분리 |
| `test_documents` | 업로드 검증, 스캔·암호·손상 PDF, 삭제 차단, 재추출, 재시작 복구 |
| `test_chunker`, `test_ollama`, `test_summaries` | 분할, LLM 오류 변환, 요약 흐름·중지·재시도 |
| `test_notion_blocks`, `test_notion_client`, `test_notion` | 블록 변환·분할, API 오류·재시도, 저장·갱신·사용자 분리 |

가짜 Notion 서버는 실제 제한(블록 100개, 텍스트 2000자, 중첩 깊이)을 검사하지만 실제 Notion과 완전히 같지는 않습니다. 릴리스 전에는 실제 Notion에서 한 번 확인하세요.

## API 요약

| 영역 | 엔드포인트 |
|---|---|
| 인증 | `GET /api/auth/notion/login`, `GET /api/auth/notion/callback`, `GET /api/auth/me`, `POST /api/auth/logout` |
| 과목·시간표 | `GET /api/subjects`, `PUT·DELETE /api/subjects/{id}`(삭제 시 `?move_to=`로 자료 이동), `GET·POST /api/timetables`, `PUT·DELETE /api/timetables/{id}` |
| 자료 | `POST·GET /api/documents`, `GET·DELETE /api/documents/{id}`, `POST /api/documents/{id}/extract` |
| 요약 | `POST·GET /api/summaries/{document_id}`, `POST /api/summaries/{document_id}/cancel` |
| Notion | `GET /api/notion/status`, `GET /api/notion/pages`, `PUT /api/notion/parent`, `POST /api/notion/documents/{id}` |

모든 API는 로그인(세션 쿠키)이 필요하며, 다른 사용자의 데이터에는 404를 돌려줍니다.

## 알아둘 점 (한계)

- **표·다단 슬라이드**: 텍스트 추출은 읽는 순서를 추측하는 작업이라, 표의 열이 밀리거나 제목과 설명의 순서가 섞일 수 있습니다. 표로 판별된 쪽은 요약에서 숫자 해석을 제외하고 **원문 표를 노트에 병기**하며, 노트 상단에 경고를 표시합니다. 숫자와 표는 항상 원문과 확인하세요.
- **스캔 PDF(OCR)·PPTX·HWP**: 지원하지 않습니다. 스캔본은 안내 메시지와 함께 실패 처리됩니다.
- **요약 품질**: 모델 크기에 좌우됩니다. 3b 모델은 JSON 형식을 깨뜨릴 수 있으며, 그럴 땐 다시 요약하거나 더 큰 모델(`OLLAMA_MODEL`)을 쓰세요.
- **동시 요약**: Ollama가 요청을 순서대로 처리하므로 여러 사용자가 동시에 요약하면 대기가 생깁니다.
- **Notion 페이지**: 자료나 과목을 삭제해도 이미 Notion에 저장된 페이지는 지워지지 않습니다. 재저장하면 노트 내용이 통째로 교체되므로 Notion에서 직접 고친 내용은 사라집니다.
- **요약 중지**: 처리 중인 조각 하나가 끝난 뒤에 멈춥니다.
- **DB 스키마 변경**: 마이그레이션 도구가 없습니다. 테이블에 컬럼이 추가되면 개발용 DB(`backend/data/studyflow.db`)를 지우고 다시 시작하거나 직접 `ALTER TABLE`을 해야 합니다.

## 문제 해결

| 증상 | 확인 |
|---|---|
| 로그인 시 "redirect_uri가 유효하지 않음" | Notion 통합의 Redirect URI와 `.env`의 `NOTION_REDIRECT_URI`가 정확히 같은지, `.env` 수정 후 `docker compose up -d --force-recreate app`을 했는지 |
| 로그인 후 `login_error=failed` | `app` 로그의 `Notion 토큰 교환 실패` 줄 확인. `invalid_client`면 Client ID/Secret 값 확인 |
| Notion 탭에 페이지가 없음 | 로그인 때 페이지를 공유하지 않은 경우. 다시 로그인해서 페이지를 선택 |
| `no such column` 오류 | 스키마가 바뀐 뒤 옛 DB를 쓰는 경우. DB 삭제 후 재시작 |
| `AI 서버(Ollama)에 연결할 수 없습니다` | `docker compose ps`로 ollama 컨테이너 확인 |
| `모델 ...이(가) 설치되지 않았습니다` | `docker compose exec ollama ollama pull <모델>` |
| 요약이 오래 걸림 | CPU에서는 정상일 수 있음. 더 작은 모델 또는 `CHUNK_CHARS` 조정 |
| `추출 중`에서 오래 멈춤 | 서버를 재시작하면 `실패`로 바뀌고 "다시 추출"로 재시도 가능 |
| 로컬 Windows에서 테스트 시 DLL 차단 | Docker 안에서 테스트 실행 |

## 개발 메모

- 서버 시작 시 `extracting`, `summarizing` 등으로 남은 문서를 `failed`로 돌려, 서버가 죽은 뒤에도 다시 시도할 수 있습니다.
- 추출 엔진은 `backend/app/documents/extractor.py` 한 파일에만 의존하므로 교체가 쉽습니다. (PyMuPDF에서 pdftotext로 교체한 이력이 있습니다. 특정 PDF에서 PyMuPDF가 끝나지 않는 문제가 있었습니다.)
- 설계 문서는 `docs/`를 참고하세요.