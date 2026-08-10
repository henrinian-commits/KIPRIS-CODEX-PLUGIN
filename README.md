# KIPRIS - Codex용 한국 특허 검색 플러그인

KIPRIS Plus의 공식 REST API를 사용하는 개인용 로컬 도구입니다. Windows의 Codex에서
설치할 수 있는 플러그인과, 플러그인이 실행하는 STDIO MCP 서버를 한 저장소에 담았습니다.

- 로컬 STDIO만 사용합니다. 별도 HTTP 서버, 포트, Docker, VPS가 필요 없습니다.
- 외부 프록시, Smithery, LobeHub, telemetry, analytics, 외부 OCR/LLM을 사용하지 않습니다.
- API 키는 `KIPRIS_API_KEY` 환경변수에서만 읽습니다.
- 검색/상세/도면/PDF를 로컬에 캐시해 월 1,000건 제한을 아낍니다.
- 일반 검색과 상세 조회만으로 전문 PDF를 자동 다운로드하지 않습니다.

## MCP 서버와 Codex 플러그인의 차이

`plugins/kipris/src/kipris_mcp`는 KIPRIS에 접속하는 실제 STDIO MCP 서버입니다. 이 서버는
5개 도구, 입력 스키마, 캐시와 보안 검증을 제공합니다.

`plugins/kipris/.codex-plugin/plugin.json`, `.mcp.json`, `skills/`는 그 서버를 Codex에
설치 가능한 하나의 플러그인으로 묶습니다. 스킬은 검색 -> 선택 -> 상세 -> 사용자가 요청한
경우에만 도면/전문을 읽는 작업 순서를 Codex에 알려줍니다.

## 공식 사양 확인 결과

현재 KIPRIS Plus의 `특허·실용 공개·등록공보` REST 상품에는 다음이 공식 제공됩니다.

- `getAdvancedSearch`: 키워드, 출원인, 발명자, 각종 번호, IPC, 날짜 검색
- `cpcSearchInfo`: CPC 검색
- `getBibliographyDetailInfoSearch`: 출원번호 기준 공식 서지상세정보
- `getReprsntFloorPlanInfoSearch`: 대표도면 다운로드 경로
- `getPubFullTextInfoSearch`: 공개공보 PDF 다운로드 경로
- `getAnnFullTextInfoSearch`: 공고공보 PDF 다운로드 경로

공식 예시는 `http://plus.kipris.or.kr/kipo-api/kipi/...`와 `ServiceKey`를 사용합니다. 이
구현은 실제 연결 확인 결과 지원되는 HTTPS를 기본으로 사용하며, 환경변수
`KIPRIS_API_KEY`의 REST AccessKey를 `ServiceKey` 요청 파라미터로 전달합니다.

참고한 공식 문서:

- [KIPRIS Plus 특허·실용 공개·등록공보](https://plus.kipris.or.kr/portal/data/apiClas/DBII_000000000000001/view.do?kppBCode=KPP010000&kppMCode=KPP010100&kppSCode=KPP010101&menuNo=210020&subTab=SC001)
- [KIPRISPlus Open API 개발 가이드(2024.03)](https://plus.kipris.or.kr/portal/bbs/view.do?bbsId=B0000001&nttId=1060)
- [OpenAI 플러그인 패키징](https://developers.openai.com/plugins/build/plugins)
- [Codex MCP 설정](https://learn.chatgpt.com/docs/extend/mcp)
- [Codex 플러그인 사용](https://learn.chatgpt.com/docs/plugins)

## 제공 도구

### `search_patents`

키워드, 출원인, 발명자, 출원번호, 공개번호, 공고번호, 등록번호, IPC, CPC, 정확한 날짜로
특허·실용신안을 검색합니다. 기본값은 특허만 검색하며 `right_type`으로 특허, 실용신안 또는
둘 다를 선택할 수 있습니다. `sort_field`와 `sort_order`로 출원일·공개일·공고일·등록일 및
오름차순·내림차순을 지정할 수 있습니다. 검색 중 전문 PDF는 받지 않습니다.

`exact_terms`를 사용하면 현재 API 페이지의 제목·초록을 대상으로 대소문자와 전각/반각을
정규화한 직접 일치 검사를 수행합니다. 각 결과에는 `matched_terms`와 `match_evidence`가
추가됩니다. 응답의 `review_scope`는 실제 검사 건수, 반환 건수, 검사한 출원일 범위,
KIPRIS 전체 후보 수 및 다음 페이지 존재 여부를 구분합니다. `api_total_count`는 검색된 전체
후보 수이지 플러그인이 전부 검토했다는 뜻이 아닙니다.

CPC는 공식 별도 오퍼레이션이므로 다른 조건과 한 번에 결합하지 않습니다. 먼저 CPC로
검색한 뒤 결과를 좁히십시오.

### `get_patent`

출원번호, 공개번호, 등록번호 중 하나로 정확히 일치하는 한 건의 공식 서지상세정보를
가져옵니다. 공개번호나 등록번호는 먼저 정확히 일치하는 출원번호로 해석한 뒤
`getBibliographyDetailInfoSearch`를 호출합니다. 근접한 검색 결과를 대신 반환하지 않습니다.
전문 PDF는 받지 않으며, 상세 API 응답에 포함된 청구항 본문도 일반 상세조회에서는 노출하지
않습니다. 청구항을 읽으려면 사용자가 `read_fulltext`를 명시적으로 요청해야 합니다.

### `get_representative_drawing`

사용자가 대표도면을 명시적으로 요청했을 때만 공식 경로를 조회하고 이미지를 영구 캐시에
저장합니다. 검증된 공식 URL과 로컬 파일 경로를 반환합니다.

### `read_fulltext`

사용자가 전문, 공보, 청구항, 명세서, 실시예, 도면 또는 특정 페이지를 명시적으로 요청한
경우에만 호출해야 합니다. 공개/공고 PDF를 캐시하고 다음 section을 지원합니다.

`abstract`, `claims`, `independent_claims`, `description`, `embodiments`, `drawings`, `full`

`pages="10-20"`처럼 페이지를 지정할 수 있습니다. 큰 결과는 `chunk`, `next_chunk`로
나눕니다. 기본 응답 상한은 24,000자입니다.

### `get_usage_stats`

현재 월의 로컬 추정 API 호출 수, 검색/상세/전문경로/대표도면 조회 수, cache hit/miss,
저장된 PDF 개수와 캐시 위치를 보여줍니다. KIPRIS 계정의 공식 잔여량은 아닙니다.

## Windows 설치

### 1. uv 설치

공식 WinGet 패키지를 권장합니다.

```powershell
winget install --id=astral-sh.uv -e
uv --version
```

다른 설치 방법은 [uv 공식 설치 문서](https://docs.astral.sh/uv/getting-started/installation/)를
참고하십시오.

### 2. KIPRIS AccessKey 설정

실제 키를 파일이나 명령 예시에 적지 마십시오. Codex 데스크톱이 재시작 후에도 읽도록
Windows 사용자 환경변수에 설정합니다.

```powershell
[Environment]::SetEnvironmentVariable("KIPRIS_API_KEY", "여기에_실제_REST_ACCESSKEY", "User")
```

현재 PowerShell에서만 시험하려면 다음을 사용합니다.

```powershell
$env:KIPRIS_API_KEY="여기에_실제_REST_ACCESSKEY"
```

`.env` 자동 로딩은 의도적으로 지원하지 않습니다. `.env.example`에는 placeholder만 있으며
`.env`는 `.gitignore`에 포함되어 있습니다.

### 3. 로컬 marketplace 등록

절대 경로를 사용하십시오. 아래 예시의 경로는 이 작업공간 기준입니다.

```powershell
codex plugin marketplace add "C:\Users\motiv\antigravity\kipris-patent-search"
codex plugin add kipris@personal
```

플러그인 설치 전에는 `plugins\kipris` 안에서 `uv sync`, pytest, Ruff를 실행하지 마십시오.
Codex CLI는 Git 추적 여부와 무관하게 플러그인 소스 디렉터리 전체를 설치 캐시로 읽습니다.
특히 Codex 샌드박스가 만든 `.pytest_cache`에 일반 Windows 사용자 읽기 권한이 없으면
`failed to read plugin source directory: 액세스가 거부되었습니다. (os error 5)`가 발생할 수
있습니다. MCP 서버의 첫 실행 때 `uv run`이 설치 캐시 안에서 런타임 의존성을 준비합니다.

그 다음 ChatGPT/Codex 데스크톱 앱을 완전히 재시작하고 새 작업을 여십시오. 플러그인 화면의
Personal 소스에서도 `KIPRIS`를 설치할 수 있습니다.

### 4. 직접 MCP로만 등록하는 대안

플러그인을 쓰지 않을 때는 Codex의 **Settings -> MCP servers -> Add server**에서 STDIO를
선택하고 다음처럼 등록할 수 있습니다.

- name: `kipris`
- command: `uv`
- cwd: `C:\Users\motiv\antigravity\kipris-patent-search\plugins\kipris`
- args: `run`, `--no-dev`, `python`, `-m`, `kipris_mcp.server`
- 전달할 환경변수: `KIPRIS_API_KEY`

저장 후 MCP 서버를 Restart하십시오.

## 실제 사용

공식 Codex/ChatGPT 플러그인 UI는 `@`로 특정 플러그인을 명시 호출할 수 있습니다.

```text
@KIPRIS 삼성전자 HBM 관련 최근 한국 특허를 찾아줘.
```

직접 표기가 있는 결과만 필요하면 검사 범위와 원문/해석 구분을 함께 요청하십시오.

```text
@KIPRIS 삼성전자 검색 결과 첫 100건의 제목·초록에서
HBM, High Bandwidth Memory, 고대역폭 메모리가 직접 일치하는 특허만 보여줘.
검사 건수·기간·다음 페이지 여부와 일치 문구를 표시하고,
KIPRIS 반환 필드와 네 해석을 구분해줘.
```

검색 결과 뒤에는 같은 작업 안에서 자연스럽게 이어갈 수 있습니다.

```text
3번 상세정보 보여줘.
대표도면 보여줘.
공보 전문을 읽고 독립청구항을 분석해줘.
```

새로운 주제에서 다시 KIPRIS 검색을 시작할 때는 `@KIPRIS`를 명시하는 것이 가장 확실합니다.
플러그인/스킬/도구 설명은 unrelated conversation에서 자동 사용하지 말도록 강하게 제한하지만,
현재 공개 문서에서 플러그인 수준의 절대적인 “disabled-by-default” 강제 플래그는 확인되지
않았습니다.

## 캐시

Windows 기본 위치:

```text
%LOCALAPPDATA%\KIPRIS-MCP\cache
```

- 검색 TTL: 20분 (`KIPRIS_SEARCH_CACHE_TTL_SECONDS`)
- 상세 TTL: 7일 (`KIPRIS_DETAIL_CACHE_TTL_SECONDS`)
- 대표도면 메타데이터 TTL: 30일 (`KIPRIS_DRAWING_CACHE_TTL_SECONDS`)
- 다운로드한 PDF: 만료 없이 영구 보관

위치는 `KIPRIS_CACHE_DIR`로 바꿀 수 있습니다. 캐시를 삭제하려면 Codex를 종료한 뒤:

```powershell
Remove-Item -LiteralPath "$env:LOCALAPPDATA\KIPRIS-MCP\cache" -Recurse -Force
```

## 호출 제한 주의

KIPRIS 공식 2024 가이드는 무료 사용자의 모든 상품 합산 호출을 월 1,000건 이하로 안내하며,
계정 기준 초당 50건 이상 호출 시 이용이 제한될 수 있다고 설명합니다. 이 서버는 무한 retry를
하지 않고 최대 3회, 지수 백오프를 사용합니다. 캐시가 있으면 공식 API를 다시 호출하지
않습니다.

## 보안

- 키는 `KIPRIS_API_KEY` 환경변수에서만 읽습니다.
- 키를 stdout/stderr, MCP 오류, 캐시, README, 테스트에 기록하지 않습니다.
- 오류와 URL에서 `ServiceKey`, `accessKey`, `KIPRIS_API_KEY` 값을 마스킹합니다.
- XML은 entity 확장을 막는 `defusedxml`로 파싱하고 크기를 제한합니다.
- 다운로드 URL은 HTTP(S), 사용자정보/비표준 포트 부재, 공식 KIPRIS host allowlist를
  확인합니다.
- 다운로드 크기, PDF 페이지 수, MCP 텍스트 응답 크기를 제한합니다.
- 모든 파일은 sanitize된 키와 atomic write로 저장해 path traversal과 부분 파일을 막습니다.

## 개발 및 테스트

실제 API 키 없이 전부 mock으로 실행됩니다.

```powershell
$env:UV_PROJECT_ENVIRONMENT = (Join-Path (Get-Location) ".venv")
$env:UV_CACHE_DIR = (Join-Path (Get-Location) ".uv-cache")
$env:RUFF_CACHE_DIR = (Join-Path (Get-Location) ".ruff_cache\kipris")
$env:PYTHONPYCACHEPREFIX = (Join-Path (Get-Location) ".pycache\kipris")
uv sync --project .\plugins\kipris --extra dev
uv run --project .\plugins\kipris ruff check .\plugins\kipris\src .\plugins\kipris\tests
uv run --project .\plugins\kipris pytest .\plugins\kipris\tests
```

위 설정은 `.venv`, uv/Ruff 캐시, Python bytecode와 pytest 캐시를 배포 대상인
`plugins\kipris` 밖에 둡니다. pytest 캐시는 `pyproject.toml`에 따라 저장소 루트의
`.pytest_cache\kipris`에 생성됩니다.

MCP startup/schema는 실제 STDIO subprocess로 `initialize`와 `tools/list`까지 검증했습니다.

## 제거

1. Codex 플러그인 화면에서 KIPRIS를 제거합니다.
2. CLI에 등록한 repo marketplace가 더 이상 필요 없으면 확인 후 제거합니다.

```powershell
codex plugin marketplace remove personal
```

3. 원한다면 위 캐시 폴더를 삭제합니다.
4. 저장소 폴더를 삭제해도 외부 서버나 배포 자원은 남지 않습니다.

## 확인된 한계

- 실제 AccessKey로 검색, 사용량, 서지상세 API를 live 검증했지만 자동화된 테스트는 키를
  사용하지 않는 mock 기반이어서 무료 호출량을 소모하지 않습니다.
- 직접 일치 필터는 한 번에 반환된 API 페이지(최대 100건)의 제목·초록만 검사합니다. 다음
  페이지나 청구항·명세서 전문까지 자동으로 검사하지 않으며, 응답의 `review_scope`에 검사
  범위를 표시합니다.
- KIPRIS 키워드 검색 적중은 관련성 결론이 아닙니다. 직접 일치 결과와 모델의 기술적 관련성
  해석을 구분해 사용하십시오.
- KIPRIS의 `@KIPRIS` 명시 호출은 지원되지만, 플러그인 설명만으로 자동 호출을 100% 강제
  차단한다고 주장하지 않습니다.
- 일부 과거 공보는 이미지 PDF여서 텍스트가 없을 수 있습니다. 외부 OCR은 사용하지 않습니다.
- section 분리는 한국 공보의 표제어를 이용한 보수적 휴리스틱입니다. 법적 검토에는 원본 PDF
  페이지를 함께 확인하십시오.
- 대표도면은 안정성을 위해 MCP image payload 대신 검증된 URL과 로컬 캐시 경로를 반환합니다.
- PDF 도면 페이지를 이미지로 렌더링하는 기능은 포함하지 않았습니다.
- 계정의 공식 잔여 호출량을 조회하는 KIPRIS API는 확인되지 않아 로컬 추정만 제공합니다.
- 공식 날짜 오퍼레이션은 `YYYYMMDD` 한 날짜만 문서화합니다. 확인되지 않은 범위 구문을
  만들지 않았으므로 `date_from`과 `date_to`가 같은 경우만 지원합니다.

## 라이선스와 원본 사용 범위

기반 저장소 `Tech-curator/korean-patent-mcp`는 MIT 라이선스였습니다. 해당 고지와 저작권은
`LICENSE`에 보존했습니다. 이 구현은 원본의 KIPRIS 서비스/오퍼레이션 명칭을 참고했지만,
Smithery/HTTP 서버 계층은 사용하지 않고 로컬 전용 구조로 다시 작성했습니다.
