import { useEffect, useState, type SyntheticEvent } from "react";
import { api, ApiError } from "./api";
import type { NotionPage as Page, NotionStatus } from "./types";

interface Props {
    onUnauthorized: () => void;
}

export default function NotionPage({onUnauthorized}: Props) {
    const [status, setStatus] = useState<NotionStatus | null>(null);
    const [pages, setPages] = useState<Page[]>([]);
    const [query, setQuery] = useState("");
    const [loadingPages, setLoadingPages] = useState(false);
    const [saving, setSaving] = useState("");
    const [error, setError] = useState("");

    const handleError = (e: unknown) => {
        if (e instanceof ApiError && e.status === 401) {
            onUnauthorized();
            return;
        }
        setError((e as Error).message);
    };

    const loadStatus = async () => {
        try {
            setStatus(await api<NotionStatus>("/notion/status"));
        } catch (e) {
            handleError(e);
        } 
    };

    const searchPages = async (q: string) => {
       setError("");
       setLoadingPages(true);
       try {
        setPages(await api<Page[]>(`/notion/pages?query=${encodeURIComponent(q)}`));
       } catch (e) {
        handleError(e);
       } finally {
        setLoadingPages(false);
       }
    };

    useEffect(() => {
        loadStatus();
        searchPages("");
    }, []);

    const submitSearch = (e: SyntheticEvent<HTMLFormElement>) => {
        e.preventDefault();
        searchPages(query);
    };

    const selectParent = async (page: Page) => {
        setError("");
        setSaving(page.id);
        try {
            await api("/notion/parent", {
                method: "PUT",
                body: JSON.stringify({page_id: page.id}),
            });
            await loadStatus();
        } catch (e) {
            handleError(e);
        } finally {
            setSaving("");
        }
    };

    return (
        <section>
            {error && <p style={{ color: "crimson" }}>{error}</p>}

            <h2>Notion 연결 상태</h2>
            {status === null ? (
                <p>확인 중...</p>
            ) : (
                <ul>
                <li>연결: {status.connected ? "정상" : "문제 있음"}</li>
                {status.workspace_name && <li>워크스페이스: {status.workspace_name}</li>}
                <li>
                    저장 위치(부모 페이지):{" "}
                    {status.parent_ok
                    ? status.parent_page_title
                    : status.parent_page_id
                        ? "접근 불가"
                        : "선택 안 됨"}
                </li>
                {status.message && (
                    <li style={{ color: status.connected ? "inherit" : "crimson" }}>
                    {status.message}
                    {!status.connected && (
                        <>
                        {" "}
                        <a href="/api/auth/notion/login">다시 로그인</a>
                        </>
                    )}
                    </li>
                )}
                </ul>
            )}

            <h2>부모 페이지 선택</h2>
            <p>선택한 페이지 아래에 과목 페이지와 학습 노트가 만들어집니다.</p>
            <form onSubmit={submitSearch} style={{ display: "flex", gap: 8 }}>
                <input
                placeholder="페이지 검색"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                />
                <button type="submit" disabled={loadingPages}>검색</button>
            </form>

            {loadingPages ? (
                <p>불러오는 중...</p>
            ) : pages.length === 0 ? (
                <p>
                접근 가능한 페이지가 없습니다. Notion에서 이 통합에 페이지를 공유한 뒤{" "}
                <a href="/api/auth/notion/login">다시 로그인</a>해 주세요.
                </p>
            ) : (
                <ul>
                {pages.map((p) => (
                    <li key={p.id}>
                    {p.id === status?.parent_page_id ? <b>{p.title} (선택됨)</b> : p.title}{" "}
                    {p.id !== status?.parent_page_id && (
                        <button onClick={() => selectParent(p)} disabled={saving !== ""}>
                        선택
                        </button>
                    )}
                    </li>
                ))}
                </ul>
            )}
        </section>        
    );
}

