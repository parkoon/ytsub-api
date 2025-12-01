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
from dotenv import load_dotenv

# .env 파일 로드 (로컬 개발용, Railway에서는 무시됨)
load_dotenv()

# ============================================================
# 설정
# ============================================================

API_KEY = os.environ.get("API_KEY", "dev-api-key-change-me")
CORS_ORIGINS = os.environ.get(
    "CORS_ORIGINS",
    "https://ytsub.org,http://localhost:4000"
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

# 설정 값 로깅
logger.info("=" * 50)
logger.info("Server Configuration:")
logger.info(f"API_KEY: {API_KEY[:4]}{'*' * (len(API_KEY) - 4)}")
logger.info(f"CORS_ORIGINS: {CORS_ORIGINS}")
logger.info(f"ALLOWED_HOSTS: {ALLOWED_HOSTS}")
logger.info(f"REQUEST_TIMEOUT: {REQUEST_TIMEOUT}s")
logger.info("=" * 50)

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
    default_lang = info.get('language')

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


def get_available_languages(subtitles: dict, auto_captions: dict, video_language: str = None) -> list:
    """사용 가능한 언어 목록 반환 (수동 자막 + 원본 언어 자동 자막만)"""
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

    # 자동 자막: 영상 원본 언어만 포함
    if video_language and video_language in auto_captions:
        if video_language not in subtitles:  # 수동 자막이 없는 경우에만
            languages.append({
                "code": video_language,
                "name": f"{video_language} (auto)",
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
            "subtitles": cues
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
