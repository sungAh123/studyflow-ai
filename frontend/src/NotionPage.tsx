import { useEffect, useState, type ReactNode, type SyntheticEvent } from "react";
import { api, ApiError } from "./api";
import type { NotionPage as Page, NotionStatus } from "./types";

interface Props {
  onUnauthorized: () => void;
}

export default function NotionPage({ onUnauthorized }: Props) {
  const [status, setStatus] = useState<NotionStatus | null>(null);
  const [pages, setPages] = useState<Page[]>([]);
  const [query, setQuery] = useState("");
  const [loadingPages, setLoadingPages] = useState(false);
  const [saving, setSaving] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [collapsedPageIds, setCollapsedPageIds] = useState<Set<string>>(new Set());

  const handleError = (e: unknown) => {
    if (e instanceof ApiError && e.status === 401) {
      onUnauthorized();
      return;
    }
    setError(e instanceof Error ? e.message : "요청을 처리하지 못했습니다.");
  };

  const loadStatus = async () => {
    try {
      setStatus(await api<NotionStatus>("/notion/status"));
      return true;
    } catch (e) {
      handleError(e);
      return false;
    }
  };

  const searchPages = async (value: string) => {
    setError("");
    setLoadingPages(true);
    try {
      setPages(await api<Page[]>(`/notion/pages?query=${encodeURIComponent(value)}`));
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
    setNotice("");
    setSaving(page.id);
    try {
      await api("/notion/parent", {
        method: "PUT",
        body: JSON.stringify({ page_id: page.id }),
      });
      if (!(await loadStatus())) return;
      setNotice(`"${page.title}" 페이지를 저장 위치로 설정했습니다.`);
    } catch (e) {
      handleError(e);
    } finally {
      setSaving("");
    }
  };

  const pagesById = new Map(pages.map((page) => [page.id, page]));
  const childrenByParentId = new Map<string, Page[]>();
  pages.forEach((page) => {
    const parentId = page.parent_page_id;
    if (!parentId || !pagesById.has(parentId) || parentId === page.id) return;
    const children = childrenByParentId.get(parentId) ?? [];
    children.push(page);
    childrenByParentId.set(parentId, children);
  });
  const rootPages = pages.filter((page) => {
    const parentId = page.parent_page_id;
    return !parentId || !pagesById.has(parentId) || parentId === page.id;
  });

  const togglePage = (pageId: string) => {
    setCollapsedPageIds((current) => {
      const next = new Set(current);
      if (next.has(pageId)) next.delete(pageId);
      else next.add(pageId);
      return next;
    });
  };

  const renderPageTree = (page: Page, ancestors = new Set<string>()): ReactNode => {
    if (ancestors.has(page.id)) return null;
    const nextAncestors = new Set(ancestors).add(page.id);
    const children = childrenByParentId.get(page.id) ?? [];
    const hasChildren = children.length > 0;
    const collapsed = collapsedPageIds.has(page.id);
    const selected = page.id === status?.parent_page_id && status.parent_ok;

    return (
      <li
        className="page-tree-node"
        key={page.id}
      >
        <article
          className={`page-result ${selected ? "is-selected" : ""}`}
        >
          <button
            className={`tree-toggle ${hasChildren ? "" : "is-leaf"}`}
            type="button"
            aria-label={hasChildren ? `${page.title} ${collapsed ? "펼치기" : "접기"}` : `${page.title} 하위 페이지 없음`}
            aria-expanded={hasChildren ? !collapsed : undefined}
            aria-hidden={!hasChildren}
            tabIndex={hasChildren ? undefined : -1}
            onClick={() => togglePage(page.id)}
            disabled={!hasChildren}
          >
            {hasChildren ? (collapsed ? "▸" : "▾") : "·"}
          </button>
          <span className={`page-icon tree-page-icon ${hasChildren ? "folder-page-icon" : ""}`} aria-hidden="true">
            {hasChildren ? "▰" : "▤"}
          </span>
          <div className="page-result-copy">
            <strong>{page.title}</strong>
            <small>{selected ? "현재 학습 노트가 저장되는 위치" : hasChildren ? `${children.length}개 하위 페이지` : "Notion 페이지"}</small>
          </div>
          {selected ? (
            <span className="selected-label"><span>✓</span> 선택됨</span>
          ) : (
            <button className="button button-secondary button-small" onClick={() => selectParent(page)} disabled={saving !== ""}>
              {saving === page.id ? "저장 중..." : "이 페이지 선택"}
            </button>
          )}
          {page.url && <a className="page-open-link" href={page.url} target="_blank" rel="noreferrer" aria-label={`${page.title} Notion에서 열기`}>↗</a>}
        </article>
        {hasChildren && !collapsed && (
          <ul className="page-tree-children">
            {children.map((child) => renderPageTree(child, nextAncestors))}
          </ul>
        )}
      </li>
    );
  };

  return (
    <section className="page-content">
      <div className="page-heading">
        <div>
          <p className="eyebrow">CONNECTED WORKSPACE</p>
          <h1>Notion 연동</h1>
          <p className="page-description">학습 노트를 저장할 워크스페이스와 페이지를 설정하세요.</p>
        </div>
        <div className="notion-heading-mark" aria-hidden="true">N</div>
      </div>

      {error && <div className="alert alert-error" role="alert">{error}</div>}
      {notice && <div className="alert alert-success" role="status">{notice}</div>}

      <section className="panel connection-panel">
        <div className="panel-heading">
          <div>
            <p className="eyebrow">ACCOUNT</p>
            <h2>연결 상태</h2>
          </div>
          {status && (
            <span className={`status-badge ${status.connected ? "status-done" : "status-failed"}`}>
              <i className="connection-indicator" />
              {status.connected ? "연결됨" : "연결 필요"}
            </span>
          )}
        </div>
        {status === null ? (
          <div className="connection-loading"><span className="status-spinner" />연결 상태를 확인하고 있어요.</div>
        ) : (
          <div className="connection-details">
            <div className="notion-account-icon" aria-hidden="true">N</div>
            <div className="connection-copy">
              <strong>{status.workspace_name ?? "Notion 워크스페이스"}</strong>
              <span>{status.connected ? "StudyFlow AI가 워크스페이스에 연결되어 있습니다." : status.message ?? "Notion 계정을 연결해 학습 자료를 저장하세요."}</span>
            </div>
            {!status.connected && (
              <a className="button button-primary" href="/api/auth/notion/login">
                Notion 연결하기 <span aria-hidden="true">→</span>
              </a>
            )}
          </div>
        )}
        {status?.connected && status.message && <p className="connection-message">{status.message}</p>}
      </section>

      <section className="panel parent-panel">
        <div className="panel-heading">
          <div>
            <p className="eyebrow">DEFAULT DESTINATION</p>
            <h2>학습 노트 저장 위치</h2>
            <p>선택한 페이지 아래에 과목 페이지와 학습 노트가 생성됩니다.</p>
          </div>
          <span className="form-step">⌂</span>
        </div>

        <div className={`selected-page ${status?.parent_ok ? "selected-page-active" : ""}`}>
          <span className="page-icon" aria-hidden="true">▤</span>
          <div className="selected-page-copy">
            <small>현재 선택된 페이지</small>
            <strong>
              {status === null ? "확인 중..." : status.parent_ok
                ? status.parent_page_title
                : status.parent_page_id ? "선택한 페이지에 접근할 수 없습니다" : "저장 위치를 선택해 주세요"}
            </strong>
          </div>
          <span className={`selection-indicator ${status?.parent_ok ? "is-selected" : ""}`} aria-label={status?.parent_ok ? "선택됨" : "선택되지 않음"}>
            {status?.parent_ok ? "✓" : "○"}
          </span>
        </div>

        {status?.parent_page_id && !status.parent_ok && (
          <div className="alert alert-warning">선택한 페이지를 찾을 수 없어요. 공유 권한을 확인하거나 다른 페이지를 선택하세요.</div>
        )}

        <div className="page-picker-heading">
          <div><h3>페이지 선택</h3><p>연결된 Notion에서 저장 위치를 검색할 수 있어요.</p></div>
          <span className="soft-badge">{pages.length}개 페이지</span>
        </div>
        <form className="page-search" onSubmit={submitSearch}>
          <label className="search-input">
            <span aria-hidden="true">⌕</span>
            <input
              aria-label="Notion 페이지 검색"
              placeholder="페이지 이름으로 검색"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </label>
          <button className="button button-secondary" type="submit" disabled={loadingPages}>
            {loadingPages ? "검색 중..." : "검색"}
          </button>
        </form>

        {loadingPages ? (
          <div className="picker-message"><span className="status-spinner" />페이지를 불러오고 있어요.</div>
        ) : pages.length === 0 ? (
          <div className="empty-state page-empty">
            <span className="empty-icon">⌕</span>
            <h3>접근 가능한 페이지가 없습니다</h3>
            <p>Notion에서 페이지를 이 통합에 공유한 뒤 다시 불러와 주세요.</p>
            <a href="/api/auth/notion/login">Notion 다시 연결하기 <span aria-hidden="true">↗</span></a>
          </div>
        ) : (
          <ul className="page-tree" aria-label="Notion 페이지 검색 결과">
            {rootPages.map((page) => renderPageTree(page))}
          </ul>
        )}
      </section>
    </section>
  );
}
