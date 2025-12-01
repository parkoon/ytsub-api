# YTSub API 클라이언트 연동 가이드

React Query + Axios를 사용한 YouTube 자막 API 연동 가이드입니다.

## 목차

1. [React + React Query + Axios 연동](#react--react-query--axios-연동)
2. [TypeScript 타입 정의](#typescript-타입-정의)
3. [에러 핸들링](#에러-핸들링)
4. [보안 권장사항](#보안-권장사항)
5. [추가 예제](#추가-예제)

---

## React + React Query + Axios 연동

### 1. 패키지 설치

```bash
npm install axios @tanstack/react-query
# 또는
yarn add axios @tanstack/react-query
```

### 2. 환경변수 설정

`.env` 파일 생성:

```bash
REACT_APP_YTSUB_API_URL=https://api.ytsub.org
REACT_APP_YTSUB_API_KEY=your-api-key-here
```

**⚠️ 보안 경고**: API Key가 클라이언트에 노출됩니다. 프로덕션에서는 백엔드 프록시를 사용하는 것을 권장합니다.

### 3. TypeScript 타입 정의

`src/types/ytsub.ts`:

```typescript
export interface SubtitleCue {
  id: string;
  index: number;
  startTime: number;
  endTime: number;
  text: string;
}

export interface AvailableLanguage {
  code: string;
  name: string;
  isAuto: boolean;
}

export interface SubtitleResponse {
  videoId: string;
  title: string;
  duration: number;
  thumbnail: string;
  language: string;
  languageName: string;
  isAuto: boolean;
  languages: AvailableLanguage[];
  cues: SubtitleCue[];
}

export interface SubtitleError {
  detail: string;
}
```

### 4. Axios 인스턴스 설정

`src/lib/axios.ts`:

```typescript
import axios from "axios";

export const ytsubApi = axios.create({
  baseURL: process.env.REACT_APP_YTSUB_API_URL,
  headers: {
    "X-API-Key": process.env.REACT_APP_YTSUB_API_KEY || "",
  },
  timeout: 30000, // 30초
});

// 응답 인터셉터 (에러 처리)
ytsubApi.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response) {
      // 서버 응답이 있는 경우
      const detail = error.response.data?.detail || error.message;
      throw new Error(detail);
    } else if (error.request) {
      // 요청은 보냈지만 응답이 없는 경우
      throw new Error("네트워크 연결을 확인해주세요.");
    } else {
      throw new Error(error.message);
    }
  }
);
```

### 5. React Query 설정

`src/App.tsx` 또는 `src/index.tsx`:

```typescript
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ReactQueryDevtools } from "@tanstack/react-query-devtools";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 1000 * 60 * 5, // 5분
      gcTime: 1000 * 60 * 60, // 1시간 (cacheTime은 gcTime으로 변경됨)
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <YourApp />
      <ReactQueryDevtools initialIsOpen={false} />
    </QueryClientProvider>
  );
}
```

### 6. API 서비스 함수

`src/services/subtitle.service.ts`:

```typescript
import { ytsubApi } from "@/lib/axios";
import type { SubtitleResponse } from "@/types/ytsub";

export const subtitleService = {
  getSubtitle: async (videoId: string): Promise<SubtitleResponse> => {
    const { data } = await ytsubApi.get<SubtitleResponse>("/api/subtitle", {
      params: { v: videoId },
    });
    return data;
  },
};
```

### 7. Custom Hook

`src/hooks/useSubtitle.ts`:

```typescript
import { useQuery, UseQueryOptions } from "@tanstack/react-query";
import { subtitleService } from "@/services/subtitle.service";
import type { SubtitleResponse } from "@/types/ytsub";

export function useSubtitle(
  videoId: string | null,
  options?: Omit<
    UseQueryOptions<SubtitleResponse, Error>,
    "queryKey" | "queryFn"
  >
) {
  return useQuery<SubtitleResponse, Error>({
    queryKey: ["subtitle", videoId],
    queryFn: () => {
      if (!videoId) throw new Error("Video ID is required");
      return subtitleService.getSubtitle(videoId);
    },
    enabled: !!videoId,
    ...options,
  });
}
```

### 8. React 컴포넌트 사용 예제

`src/components/SubtitleViewer.tsx`:

```typescript
import { useState } from "react";
import { useSubtitle } from "@/hooks/useSubtitle";

export default function SubtitleViewer() {
  const [videoId, setVideoId] = useState("");
  const [searchVideoId, setSearchVideoId] = useState<string | null>(null);

  const { data, isLoading, error, refetch } = useSubtitle(searchVideoId);

  const handleSearch = () => {
    if (videoId.trim()) {
      setSearchVideoId(videoId.trim());
    }
  };

  return (
    <div className="p-6 max-w-4xl mx-auto">
      <div className="mb-6">
        <div className="flex gap-2">
          <input
            type="text"
            value={videoId}
            onChange={(e) => setVideoId(e.target.value)}
            onKeyPress={(e) => e.key === "Enter" && handleSearch()}
            placeholder="YouTube Video ID (예: dQw4w9WgXcQ)"
            className="flex-1 px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
          />
          <button
            onClick={handleSearch}
            disabled={isLoading}
            className="px-6 py-2 bg-blue-500 text-white rounded-lg hover:bg-blue-600 disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {isLoading ? "로딩 중..." : "자막 가져오기"}
          </button>
        </div>
      </div>

      {error && (
        <div className="bg-red-50 border border-red-200 text-red-700 px-4 py-3 rounded-lg mb-6">
          <p className="font-semibold">오류 발생</p>
          <p>{error.message}</p>
        </div>
      )}

      {data && (
        <div>
          <div className="mb-6">
            <h2 className="text-2xl font-bold mb-2">{data.title}</h2>
            <div className="flex items-center gap-4 text-gray-600">
              <span>
                언어: {data.languageName}
                {data.isAuto && " (자동생성)"}
              </span>
              <span>
                길이: {Math.floor(data.duration / 60)}:
                {(data.duration % 60).toString().padStart(2, "0")}
              </span>
              <span>자막 수: {data.cues.length}개</span>
            </div>
          </div>

          <div className="space-y-3">
            {data.cues.map((cue) => (
              <div
                key={cue.id}
                className="border-l-4 border-blue-500 bg-gray-50 pl-4 py-3 rounded-r"
              >
                <div className="text-sm text-gray-500 mb-1">
                  {formatTime(cue.startTime)} → {formatTime(cue.endTime)}
                </div>
                <p className="text-gray-800">{cue.text}</p>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

// 밀리초를 MM:SS 형식으로 변환
function formatTime(ms: number): string {
  const seconds = Math.floor(ms / 1000);
  const minutes = Math.floor(seconds / 60);
  const remainingSeconds = seconds % 60;
  return `${minutes}:${remainingSeconds.toString().padStart(2, "0")}`;
}
```

---

## TypeScript 타입 정의

### 유틸리티 함수 포함 타입

`src/utils/subtitle.utils.ts`:

```typescript
import type { SubtitleCue } from "@/types/ytsub";

export class SubtitleUtils {
  // 시간 포맷팅
  static formatTime(ms: number): string {
    const seconds = Math.floor(ms / 1000);
    const minutes = Math.floor(seconds / 60);
    const hours = Math.floor(minutes / 60);

    if (hours > 0) {
      return `${hours}:${(minutes % 60).toString().padStart(2, "0")}:${(
        seconds % 60
      )
        .toString()
        .padStart(2, "0")}`;
    }
    return `${minutes}:${(seconds % 60).toString().padStart(2, "0")}`;
  }

  // 특정 시간대의 자막 찾기
  static findCueAtTime(
    cues: SubtitleCue[],
    timeMs: number
  ): SubtitleCue | null {
    return (
      cues.find((cue) => timeMs >= cue.startTime && timeMs <= cue.endTime) ||
      null
    );
  }

  // SRT 형식으로 변환
  static toSRT(cues: SubtitleCue[]): string {
    return cues
      .map((cue) => {
        const start = this.formatSRTTime(cue.startTime);
        const end = this.formatSRTTime(cue.endTime);
        return `${cue.index}\n${start} --> ${end}\n${cue.text}\n`;
      })
      .join("\n");
  }

  // VTT 형식으로 변환
  static toVTT(cues: SubtitleCue[]): string {
    let vtt = "WEBVTT\n\n";
    cues.forEach((cue) => {
      const start = this.formatVTTTime(cue.startTime);
      const end = this.formatVTTTime(cue.endTime);
      vtt += `${start} --> ${end}\n${cue.text}\n\n`;
    });
    return vtt;
  }

  private static formatSRTTime(ms: number): string {
    const seconds = Math.floor(ms / 1000);
    const minutes = Math.floor(seconds / 60);
    const hours = Math.floor(minutes / 60);
    const milliseconds = ms % 1000;

    return `${hours.toString().padStart(2, "0")}:${(minutes % 60)
      .toString()
      .padStart(2, "0")}:${(seconds % 60)
      .toString()
      .padStart(2, "0")},${milliseconds.toString().padStart(3, "0")}`;
  }

  private static formatVTTTime(ms: number): string {
    const seconds = Math.floor(ms / 1000);
    const minutes = Math.floor(seconds / 60);
    const hours = Math.floor(minutes / 60);
    const milliseconds = ms % 1000;

    return `${hours.toString().padStart(2, "0")}:${(minutes % 60)
      .toString()
      .padStart(2, "0")}:${(seconds % 60)
      .toString()
      .padStart(2, "0")}.${milliseconds.toString().padStart(3, "0")}`;
  }
}
```

---

## 에러 핸들링

### Axios 에러 처리

```typescript
import { AxiosError } from "axios";
import type { SubtitleError } from "@/types/ytsub";

export function handleSubtitleError(error: unknown): string {
  if (error instanceof AxiosError) {
    const subtitleError = error.response?.data as SubtitleError | undefined;

    switch (error.response?.status) {
      case 400:
        return "잘못된 YouTube URL 또는 ID입니다.";
      case 401:
        return "API 인증에 실패했습니다. API Key를 확인해주세요.";
      case 404:
        return (
          subtitleError?.detail || "영상을 찾을 수 없거나 자막이 없습니다."
        );
      case 429:
        return "요청 횟수 제한을 초과했습니다. 잠시 후 다시 시도해주세요.";
      case 504:
        return "요청 시간이 초과되었습니다. 다시 시도해주세요.";
      default:
        return subtitleError?.detail || "알 수 없는 오류가 발생했습니다.";
    }
  }

  if (error instanceof Error) {
    return error.message;
  }

  return "알 수 없는 오류가 발생했습니다.";
}
```

### React Query 에러 처리 예제

```typescript
import { useSubtitle } from "@/hooks/useSubtitle";
import { handleSubtitleError } from "@/utils/error-handler";

export function SubtitleComponent({ videoId }: { videoId: string }) {
  const { data, isLoading, error } = useSubtitle(videoId, {
    retry: (failureCount, error) => {
      // 401, 404는 재시도하지 않음
      if (error instanceof AxiosError) {
        if ([401, 404].includes(error.response?.status || 0)) {
          return false;
        }
      }
      return failureCount < 2;
    },
    staleTime: 1000 * 60 * 60, // 1시간
  });

  if (isLoading) return <div>로딩 중...</div>;
  if (error) return <div className="error">{handleSubtitleError(error)}</div>;
  if (!data) return null;

  return <div>{/* 자막 렌더링 */}</div>;
}
```

---

## 보안 권장사항

### ⚠️ 중요: API Key 보안

현재 방식은 **API Key가 클라이언트에 노출**됩니다. 다음 방법들을 고려하세요:

### 1. 백엔드 프록시 사용 (권장)

프론트엔드에서 직접 API를 호출하지 말고, 백엔드 서버를 통해 프록시하세요.

**Node.js/Express 예제:**

```javascript
// server.js
app.get("/api/subtitle", async (req, res) => {
  const { v } = req.query;

  try {
    const response = await axios.get(
      `${process.env.YTSUB_API_URL}/api/subtitle`,
      {
        params: { v },
        headers: {
          "X-API-Key": process.env.YTSUB_API_KEY, // 서버에서만 사용
        },
      }
    );
    res.json(response.data);
  } catch (error) {
    res.status(error.response?.status || 500).json({
      error: error.response?.data?.detail || "Internal server error",
    });
  }
});
```

그 다음 프론트엔드에서:

```typescript
// src/lib/axios.ts
export const ytsubApi = axios.create({
  baseURL: "/api", // 자신의 백엔드 호출
  // X-API-Key 헤더 제거
});
```

### 2. 환경변수 관리

```bash
# .env (Git에 커밋하지 마세요!)
REACT_APP_YTSUB_API_URL=https://api.ytsub.org
REACT_APP_YTSUB_API_KEY=your-secret-key
```

`.gitignore`에 추가:

```
.env
.env.local
.env.production
```

### 3. Rate Limiting 고려

API는 IP당 20회/분 제한이 있습니다. 클라이언트에서 debounce를 적용하세요:

```typescript
import { useMemo } from "react";
import debounce from "lodash/debounce";

const debouncedSearch = useMemo(
  () => debounce((videoId: string) => setSearchVideoId(videoId), 500),
  []
);
```

### 4. 프로덕션 체크리스트

- [ ] API Key를 백엔드에서만 사용
- [ ] `.env` 파일을 Git에서 제외
- [ ] CORS 설정 확인 (API 서버에서 도메인 허용)
- [ ] 에러 메시지를 사용자 친화적으로 변환
- [ ] Rate Limiting 대응 (debounce, 재시도 전략)

---

## 추가 예제

### 1. YouTube Player와 자막 동기화

```typescript
import { useEffect, useState } from "react";
import YouTube from "react-youtube";
import { useSubtitle } from "@/hooks/useSubtitle";
import type { SubtitleCue } from "@/types/ytsub";

export function VideoWithSubtitle({ videoId }: { videoId: string }) {
  const [player, setPlayer] = useState<any>(null);
  const [currentCue, setCurrentCue] = useState<SubtitleCue | null>(null);
  const { data } = useSubtitle(videoId);

  useEffect(() => {
    if (!player || !data) return;

    const interval = setInterval(() => {
      const currentTime = player.getCurrentTime() * 1000; // ms로 변환
      const cue = data.cues.find(
        (c) => currentTime >= c.startTime && currentTime <= c.endTime
      );
      setCurrentCue(cue || null);
    }, 100);

    return () => clearInterval(interval);
  }, [player, data]);

  return (
    <div className="relative">
      <YouTube videoId={videoId} onReady={(e) => setPlayer(e.target)} />
      {currentCue && (
        <div className="absolute bottom-0 left-0 right-0 bg-black bg-opacity-75 text-white p-4 text-center">
          {currentCue.text}
        </div>
      )}
    </div>
  );
}
```

### 2. 자막 다운로드

```typescript
import { SubtitleUtils } from "@/utils/subtitle.utils";
import type { SubtitleResponse } from "@/types/ytsub";

export function downloadSubtitle(
  subtitle: SubtitleResponse,
  format: "srt" | "vtt" = "srt"
) {
  const content =
    format === "srt"
      ? SubtitleUtils.toSRT(subtitle.cues)
      : SubtitleUtils.toVTT(subtitle.cues);

  const blob = new Blob([content], { type: "text/plain;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${subtitle.videoId}-${subtitle.language}.${format}`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

// 사용 예제
function DownloadButton({ subtitle }: { subtitle: SubtitleResponse }) {
  return (
    <div className="flex gap-2">
      <button onClick={() => downloadSubtitle(subtitle, "srt")}>
        SRT 다운로드
      </button>
      <button onClick={() => downloadSubtitle(subtitle, "vtt")}>
        VTT 다운로드
      </button>
    </div>
  );
}
```

### 3. 검색 기록 관리 (localStorage)

```typescript
import { useEffect, useState } from "react";

export function useSearchHistory() {
  const [history, setHistory] = useState<string[]>([]);

  useEffect(() => {
    const saved = localStorage.getItem("subtitle-search-history");
    if (saved) {
      setHistory(JSON.parse(saved));
    }
  }, []);

  const addToHistory = (videoId: string) => {
    const newHistory = [
      videoId,
      ...history.filter((id) => id !== videoId),
    ].slice(0, 10);
    setHistory(newHistory);
    localStorage.setItem("subtitle-search-history", JSON.stringify(newHistory));
  };

  const clearHistory = () => {
    setHistory([]);
    localStorage.removeItem("subtitle-search-history");
  };

  return { history, addToHistory, clearHistory };
}
```

---

## 패키지 버전

```json
{
  "dependencies": {
    "axios": "^1.6.0",
    "@tanstack/react-query": "^5.0.0",
    "@tanstack/react-query-devtools": "^5.0.0"
  }
}
```

## 문의

문제가 발생하면 GitHub Issues에 제보해주세요.
