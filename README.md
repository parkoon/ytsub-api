# YTSub API

YouTube 자막 추출 API 서버 (yt-dlp 기반)

## 기능

- YouTube 영상 자막 자동 추출
- 여러 언어 지원 (수동/자동 자막)
- API Key 기반 인증
- Rate Limiting (IP당 20회/분)
- CORS 및 보안 설정

## 빠른 시작

### 1. 의존성 설치

```bash
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 2. 환경변수 설정

```bash
cp .env.example .env
# .env 파일을 열어서 API_KEY를 강력한 값으로 변경
```

### 3. 서버 실행

```bash
# 가상환경 활성화
source venv/bin/activate  # Windows: venv\Scripts\activate

# API Key 설정 및 서버 실행
export API_KEY="test-key-12345"
uvicorn main:app --reload
```

## API 사용법

### 헬스체크

```bash
curl http://localhost:8000/
# {"status":"ok"}
```

### 자막 가져오기

```bash
curl -H "X-API-Key: test-key-12345" \
  "http://localhost:8000/api/subtitle?v=dQw4w9WgXcQ"
```

## 응답 형식

```json
{
  "videoId": "dQw4w9WgXcQ",
  "title": "Video Title",
  "duration": 212,
  "thumbnail": "https://...",
  "language": "en",
  "languageName": "English",
  "isAuto": false,
  "availableLanguages": [
    { "code": "en", "name": "English", "isAuto": false }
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

## Railway 배포

### 1. GitHub 푸시

```bash
git init
git add .
git commit -m "Initial commit"
git remote add origin https://github.com/USERNAME/ytsub-api.git
git push -u origin main
```

### 2. Railway 설정

1. https://railway.app 접속
2. "New Project" → "Deploy from GitHub repo"
3. 저장소 선택 (Dockerfile 자동 감지)

### 3. 환경변수 설정

Railway Dashboard → Variables:

```
API_KEY=your-secure-random-key
CORS_ORIGINS=https://ytsub.org
ALLOWED_HOSTS=api.ytsub.org,*.up.railway.app
REQUEST_TIMEOUT=30
```

API Key 생성:

```bash
openssl rand -hex 32
# 또는
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

### 4. 도메인 설정

- Railway Dashboard → Settings → Networking → Generate Domain
- 커스텀 도메인: CNAME 레코드 추가 (`api.ytsub.org` → `xxx.up.railway.app`)

## 보안 기능

- API Key 인증
- Rate Limiting (20회/분)
- CORS 설정
- Trusted Host 검증
- Request Timeout
- Input Validation
- Error Sanitization
- 요청 로깅

## 프로젝트 구조

```
ytsub-api/
├── main.py           # FastAPI 애플리케이션
├── requirements.txt  # Python 의존성
├── Dockerfile        # 컨테이너 설정
├── .env.example      # 환경변수 예제
├── .gitignore        # Git 제외 파일
├── SPEC.md          # 상세 스펙 문서
└── README.md        # 프로젝트 문서
```

## 개발

```bash
# 로컬 개발 서버
uvicorn main:app --reload

# 로그 확인
# 터미널에 실시간 출력됨
```

## 라이선스

MIT

## 참고

- [yt-dlp 문서](https://github.com/yt-dlp/yt-dlp)
- [FastAPI 문서](https://fastapi.tiangolo.com)
- [Railway 문서](https://docs.railway.app)
