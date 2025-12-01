# YTSub API Server 구현 가이드

yt-dlp를 사용하여 YouTube 영상 정보와 자막을 추출하는 API 서버.

## 개요

| 항목            | 내용                                     |
| --------------- | ---------------------------------------- |
| 목적            | YouTube 자막 추출 API                    |
| 언어            | Python 3.11+                             |
| 프레임워크      | FastAPI                                  |
| 핵심 라이브러리 | yt-dlp                                   |
| 배포            | Railway (Docker)                         |
| 도메인          | api.ytsub.org (또는 Railway 기본 도메인) |

## 프로젝트 구조

```
ytsub-api/
├── main.py           # FastAPI 앱
├── requirements.txt  # 의존성
├── Dockerfile        # Docker 설정
└── README.md
```

## API 엔드포인트

### 1. 헬스체크

```
GET /
Response: { "status": "ok" }
```

### 2. 자막 데이터 (단일 API)

```
GET /api/subtitle?v={videoId}
Headers: X-API-Key: {API_KEY}

Response:
{
  "videoId": "dQw4w9WgXcQ",
  "title": "Video Title",
  "duration": 212,
  "thumbnail": "https://i.ytimg.com/vi/dQw4w9WgXcQ/maxresdefault.jpg",
  "language": "en",
  "languageName": "English",
  "isAuto": false,
  "availableLanguages": [
    { "code": "en", "name": "English", "isAuto": false },
    { "code": "ko", "name": "Korean", "isAuto": false },
    { "code": "en", "name": "en (auto)", "isAuto": true }
  ],
  "cues": [
    {
      "id": "dQw4w9WgXcQ-1",
      "index": 1,
      "startTime": 18000,
      "endTime": 21500,
      "text": "We're no strangers to love"
    }
  ]
}
```

### 기본 언어 선택 로직

```
1. 영상 기본 언어(defaultAudioLanguage) 자막이 있으면 선택
2. 없으면 수동 자막 중 첫 번째
3. 그것도 없으면 자동 자막 중 첫 번째
4. 자막이 아예 없으면 404 에러
```

### 에러 응답

```json
{ "detail": "Invalid API Key" }           // 401
{ "detail": "Rate limit exceeded" }       // 429
{ "detail": "Invalid YouTube URL or ID" } // 400
{ "detail": "Video not found" }           // 404
```

---

## 보안

### 적용된 보안 조치

| 보안                   | 설명                               |
| ---------------------- | ---------------------------------- |
| **API Key**            | 허용된 클라이언트만 접근           |
| **Rate Limiting**      | IP당 요청 횟수 제한                |
| **CORS**               | 허용된 도메인만 브라우저 요청 가능 |
| **Trusted Hosts**      | 허용된 호스트만 요청 가능          |
| **Request Timeout**    | yt-dlp 요청 30초 제한              |
| **Input Validation**   | Video ID 형식 검증                 |
| **Error Sanitization** | 내부 에러 메시지 숨김              |
| **Logging**            | 의심스러운 요청 기록               |

### 보안 설정 요약

```
Rate Limit:
  - /api/subtitle: 20회/분 (IP당)

API Key:
  - Header: X-API-Key
  - 환경변수: API_KEY

CORS Origins:
  - https://ytsub.org
  - http://localhost:3000
```

---

## 구현

### requirements.txt

```
fastapi==0.115.0
uvicorn[standard]==0.30.0
yt-dlp==2024.12.6
slowapi==0.1.9
python-dotenv==1.0.0
```

### Dockerfile

```dockerfile
FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py .

EXPOSE 8000

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
```

### main.py

```python
import os
import re
import json
import logging
import urllib.request
from typing import Optional
import asyncio
from concurrent.futures import ThreadPoolExecutor

import yt_dlp
from fastapi import FastAPI, HTTPException, Request, Depends, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

# ============================================================
# 설정
# ============================================================

API_KEY = os.environ.get("API_KEY", "dev-api-key-change-me")
CORS_ORIGINS = os.environ.get(
    "CORS_ORIGINS",
    "https://ytsub.org,http://localhost:3000"
).split(",")
ALLOWED_HOSTS = os.environ.get(
    "ALLOWED_HOSTS",
    "api.ytsub.org,localhost,127.0.0.1"
).split(",")
REQUEST_TIMEOUT = int(os.environ.get("REQUEST_TIMEOUT", "30"))

# 로깅
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Rate Limiter
limiter = Limiter(key_func=get_remote_address)

# Thread pool
executor = ThreadPoolExecutor(max_workers=4)

# ============================================================
# FastAPI 앱
# ============================================================

app = FastAPI(
    title="YTSub API",
    description="YouTube 자막 추출 API",
    version="1.0.0",
    docs_url=None,
    redoc_url=None,
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=ALLOWED_HOSTS
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["GET"],
    allow_headers=["X-API-Key", "Content-Type"],
)

# ============================================================
# 유틸리티
# ============================================================

def verify_api_key(x_api_key: Optional[str] = Header(None)) -> str:
    """API Key 검증"""
    if not x_api_key:
        logger.warning("Missing API Key")
        raise HTTPException(status_code=401, detail="Missing API Key")

    if x_api_key != API_KEY:
        logger.warning(f"Invalid API Key attempt: {x_api_key[:8]}...")
        raise HTTPException(status_code=401, detail="Invalid API Key")

    return x_api_key


def extract_video_id(url_or_id: str) -> str:
    """YouTube URL 또는 ID에서 video ID 추출"""
    if not url_or_id:
        raise ValueError("Video ID is required")

    if len(url_or_id) > 200:
        raise ValueError("Input too long")

    patterns = [
        r'(?:v=|youtu\.be/)([a-zA-Z0-9_-]{11})',
        r'^([a-zA-Z0-9_-]{11})$'
    ]

    for pattern in patterns:
        match = re.search(pattern, url_or_id)
        if match:
            video_id = match.group(1)
            if re.match(r'^[a-zA-Z0-9_-]{11}$', video_id):
                return video_id

    raise ValueError("Invalid YouTube URL or ID")


def log_request(request: Request, video_id: str = None):
    """요청 로깅"""
    client_ip = get_remote_address(request)
    user_agent = request.headers.get("user-agent", "unknown")
    logger.info(
        f"Request: {request.url.path} | "
        f"IP: {client_ip} | "
        f"Video: {video_id or 'N/A'} | "
        f"UA: {user_agent[:50]}"
    )


def select_default_language(info: dict, subtitles: dict, auto_captions: dict) -> tuple[str, str, bool]:
    """
    기본 언어 선택 로직:
    1. 영상 기본 언어(defaultAudioLanguage) 자막이 있으면 선택
    2. 없으면 수동 자막 중 첫 번째
    3. 그것도 없으면 자동 자막 중 첫 번째

    Returns: (language_code, language_name, is_auto)
    """
    default_lang = info.get('language')  # 영상 기본 언어

    # 1. 기본 언어 자막이 있으면 선택
    if default_lang:
        if default_lang in subtitles:
            tracks = subtitles[default_lang]
            name = tracks[0].get('name', default_lang) if tracks else default_lang
            return (default_lang, name, False)
        if default_lang in auto_captions:
            return (default_lang, f"{default_lang} (auto)", True)

    # 2. 수동 자막 중 첫 번째
    if subtitles:
        first_lang = list(subtitles.keys())[0]
        tracks = subtitles[first_lang]
        name = tracks[0].get('name', first_lang) if tracks else first_lang
        return (first_lang, name, False)

    # 3. 자동 자막 중 첫 번째
    if auto_captions:
        first_lang = list(auto_captions.keys())[0]
        return (first_lang, f"{first_lang} (auto)", True)

    # 자막 없음
    return (None, None, False)


def get_available_languages(subtitles: dict, auto_captions: dict) -> list:
    """사용 가능한 언어 목록 반환"""
    languages = []

    # 수동 자막
    for code, tracks in subtitles.items():
        name = code
        if tracks and isinstance(tracks, list) and len(tracks) > 0:
            name = tracks[0].get('name', code)
        languages.append({
            "code": code,
            "name": name,
            "isAuto": False
        })

    # 자동 자막 (수동에 없는 것만)
    for code in auto_captions.keys():
        if code not in subtitles:
            languages.append({
                "code": code,
                "name": f"{code} (auto)",
                "isAuto": True
            })

    return languages


# ============================================================
# yt-dlp 래퍼
# ============================================================

async def run_with_timeout(func, *args, timeout=REQUEST_TIMEOUT):
    """타임아웃과 함께 blocking 함수 실행"""
    loop = asyncio.get_event_loop()
    try:
        return await asyncio.wait_for(
            loop.run_in_executor(executor, func, *args),
            timeout=timeout
        )
    except asyncio.TimeoutError:
        raise HTTPException(
            status_code=504,
            detail="Request timeout"
        )


def fetch_video_info(video_id: str):
    """yt-dlp로 영상 정보 가져오기"""
    ydl_opts = {
        'skip_download': True,
        'writesubtitles': True,
        'writeautomaticsub': True,
        'quiet': True,
        'no_warnings': True,
        'socket_timeout': 10,
    }

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        return ydl.extract_info(
            f"https://www.youtube.com/watch?v={video_id}",
            download=False
        )


def fetch_subtitle_data(url: str) -> dict:
    """자막 JSON 데이터 다운로드"""
    req = urllib.request.Request(
        url,
        headers={'User-Agent': 'Mozilla/5.0'}
    )
    with urllib.request.urlopen(req, timeout=10) as response:
        return json.loads(response.read().decode())


# ============================================================
# API 엔드포인트
# ============================================================

@app.get("/")
def health():
    """헬스체크"""
    return {"status": "ok"}


@app.get("/api/subtitle")
@limiter.limit("20/minute")
async def get_subtitle(
    request: Request,
    v: str,
    api_key: str = Depends(verify_api_key)
):
    """
    자막 데이터 반환 (단일 API)
    - 기본 언어 자동 선택
    - 사용 가능한 언어 목록도 함께 반환
    """
    # 입력 검증
    try:
        video_id = extract_video_id(v)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    log_request(request, video_id)

    try:
        # 영상 정보 가져오기
        info = await run_with_timeout(fetch_video_info, video_id)

        subtitles = info.get('subtitles', {})
        auto_captions = info.get('automatic_captions', {})

        # 기본 언어 선택
        lang, lang_name, is_auto = select_default_language(
            info, subtitles, auto_captions
        )

        if not lang:
            raise HTTPException(
                status_code=404,
                detail="No subtitles available for this video"
            )

        # 자막 데이터 가져오기
        sub_data = subtitles.get(lang) or auto_captions.get(lang)

        # json3 포맷 URL 찾기
        json3_url = None
        for fmt in sub_data:
            if fmt.get('ext') == 'json3':
                json3_url = fmt.get('url')
                break

        if not json3_url:
            raise HTTPException(
                status_code=404,
                detail="No json3 format available"
            )

        # 자막 데이터 다운로드 및 변환
        json3_data = await run_with_timeout(fetch_subtitle_data, json3_url)

        cues = []
        events = json3_data.get('events', [])

        index = 1
        for event in events:
            if 'segs' not in event:
                continue

            text = ''.join(
                seg.get('utf8', '')
                for seg in event.get('segs', [])
            )
            text = text.strip()

            if not text:
                continue

            start_ms = event.get('tStartMs', 0)
            duration_ms = event.get('dDurationMs', 0)

            cues.append({
                "id": f"{video_id}-{index}",
                "index": index,
                "startTime": start_ms,
                "endTime": start_ms + duration_ms,
                "text": text
            })
            index += 1

        return {
            "videoId": video_id,
            "title": info.get('title'),
            "duration": info.get('duration'),
            "thumbnail": info.get('thumbnail'),
            "language": lang,
            "languageName": lang_name,
            "isAuto": is_auto,
            "availableLanguages": get_available_languages(subtitles, auto_captions),
            "cues": cues
        }

    except HTTPException:
        raise
    except yt_dlp.utils.DownloadError as e:
        logger.error(f"yt-dlp error for {video_id}: {e}")
        raise HTTPException(status_code=404, detail="Video not found")
    except Exception as e:
        logger.error(f"Unexpected error for {video_id}: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
```

---

## 로컬 테스트

```bash
# 가상환경 생성
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate

# 의존성 설치
pip install -r requirements.txt

# 환경변수 설정
export API_KEY="test-key-12345"

# 서버 실행
uvicorn main:app --reload

# 테스트 (API Key 포함)
curl -H "X-API-Key: test-key-12345" \
  "http://localhost:8000/api/subtitle?v=dQw4w9WgXcQ"

# API Key 없이 테스트 (401 에러 확인)
curl "http://localhost:8000/api/subtitle?v=dQw4w9WgXcQ"
# {"detail":"Missing API Key"}
```

---

## Railway 배포

### 1. GitHub 저장소 생성

```bash
git init
git add .
git commit -m "Initial commit: yt-dlp API server with security"
git remote add origin https://github.com/USERNAME/ytsub-api.git
git push -u origin main
```

### 2. Railway 프로젝트 생성

1. https://railway.app 접속
2. "New Project" 클릭
3. "Deploy from GitHub repo" 선택
4. ytsub-api 저장소 선택
5. Railway가 Dockerfile 자동 감지하여 빌드

### 3. 환경변수 설정 (중요!)

```
Railway Dashboard
  → 프로젝트 선택
  → Variables 탭
  → Add Variable
```

| 변수명            | 값                               | 설명               |
| ----------------- | -------------------------------- | ------------------ |
| `API_KEY`         | `your-secure-random-key`         | API 인증 키 (필수) |
| `CORS_ORIGINS`    | `https://ytsub.org`              | 허용된 CORS 도메인 |
| `ALLOWED_HOSTS`   | `api.ytsub.org,*.up.railway.app` | 허용된 호스트      |
| `REQUEST_TIMEOUT` | `30`                             | 요청 타임아웃 (초) |

**API_KEY 생성 방법:**

```bash
# 랜덤 키 생성
openssl rand -hex 32
# 결과: a1b2c3d4e5f6...

# 또는 Python으로
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

### 4. 도메인 설정

```
Railway Dashboard
  → 프로젝트 선택
  → Settings
  → Networking
  → Generate Domain
```

결과: `ytsub-api-xxxx.up.railway.app`

### 5. 커스텀 도메인 (선택)

```
Railway Dashboard
  → Settings
  → Networking
  → Custom Domain
  → api.ytsub.org 입력
```

Cloudflare DNS에 CNAME 레코드 추가:

| Type  | Name | Target                        | Proxy    |
| ----- | ---- | ----------------------------- | -------- |
| CNAME | api  | ytsub-api-xxxx.up.railway.app | DNS only |

---

## 프론트엔드 연동

### Next.js 환경변수 설정

```bash
# .env.local
YTSUB_API_URL=https://api.ytsub.org
YTSUB_API_KEY=your-secure-random-key
```

### 방법 1: 직접 호출 (클라이언트)

```typescript
// ⚠️ API Key가 노출됨 - 권장하지 않음
const API_URL = process.env.NEXT_PUBLIC_API_URL;
const API_KEY = process.env.NEXT_PUBLIC_API_KEY;

const res = await fetch(`${API_URL}/api/subtitle?v=${videoId}`, {
  headers: { "X-API-Key": API_KEY },
});
const data = await res.json();

// data.cues - 자막 데이터
// data.language - 선택된 언어
// data.availableLanguages - 다른 언어 목록
```

### 방법 2: Vercel Proxy 사용 (권장)

API Key를 서버에서만 사용하여 노출 방지:

```typescript
// app/api/subtitle/route.ts
export async function GET(request: Request) {
  const { searchParams } = new URL(request.url);
  const videoId = searchParams.get("v");

  if (!videoId) {
    return Response.json({ error: "Video ID is required" }, { status: 400 });
  }

  const res = await fetch(
    `${process.env.YTSUB_API_URL}/api/subtitle?v=${videoId}`,
    {
      headers: {
        "X-API-Key": process.env.YTSUB_API_KEY!,
      },
    }
  );

  if (!res.ok) {
    return Response.json(
      { error: "Failed to fetch subtitle" },
      { status: res.status }
    );
  }

  return Response.json(await res.json());
}
```

프론트엔드에서:

```typescript
// API Key 없이 호출 (Vercel이 처리)
const res = await fetch(`/api/subtitle?v=${videoId}`);
const data = await res.json();

console.log(data.title); // 영상 제목
console.log(data.language); // 선택된 언어 (예: "en")
console.log(data.cues); // 자막 데이터
console.log(data.availableLanguages); // 다른 언어 목록
```

---

## 추가 보안 권장사항

### 1. Cloudflare 프록시 (DDoS 방어)

Cloudflare DNS에서 Proxy 활성화 (주황색 구름):

| Type  | Name | Target                        | Proxy          |
| ----- | ---- | ----------------------------- | -------------- |
| CNAME | api  | ytsub-api-xxxx.up.railway.app | **Proxied** ☁️ |

Cloudflare 보안 설정:

```
Cloudflare Dashboard
  → Security
  → WAF
  → Rate limiting rules 추가
```

### 2. API Key 주기적 교체

```bash
# 새 키 생성
NEW_KEY=$(openssl rand -hex 32)

# Railway 환경변수 업데이트
# Dashboard → Variables → API_KEY 수정

# 프론트엔드 환경변수도 업데이트
# Vercel Dashboard → Settings → Environment Variables
```

### 3. 모니터링

Railway 로그 확인:

```
Railway Dashboard
  → 프로젝트 선택
  → Logs 탭
```

의심스러운 패턴 모니터링:

- 동일 IP에서 대량 요청
- 잘못된 API Key 시도
- 비정상적인 Video ID 패턴

### 4. 프로덕션 체크리스트

- [ ] API_KEY를 강력한 랜덤 값으로 설정
- [ ] CORS_ORIGINS에 프로덕션 도메인만 포함
- [ ] Swagger UI 비활성화 확인 (docs_url=None)
- [ ] Cloudflare Proxy 활성화
- [ ] Rate Limit 설정 검토
- [ ] 로그 모니터링 설정

---

## 참고

- yt-dlp 문서: https://github.com/yt-dlp/yt-dlp
- FastAPI 보안: https://fastapi.tiangolo.com/tutorial/security/
- SlowAPI (Rate Limiting): https://github.com/laurentS/slowapi
- Railway 문서: https://docs.railway.app
- Cloudflare WAF: https://developers.cloudflare.com/waf/
