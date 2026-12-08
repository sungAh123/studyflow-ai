import { useEffect, useRef, useState, type DragEvent, type SyntheticEvent } from "react";
import { api, ApiError } from "./api";
import type {
  DocStatus,
  DocumentDetail,
  DocumentItem,
  Subject,
  SummaryResult,
  SaveResult,
} from "./types";

const STATUS_LABEL: Record<DocStatus, string> = {
  uploaded: "업로드됨",
  extracting: "텍스트 추출 중",
  extracted: "추출 완료",
  summarizing: "AI 요약 중",
  cancelling: "중지 중",
  done: "요약 완료",
  failed: "처리 실패",
};

const BUSY_STATUSES: DocStatus[] = ["uploaded", "extracting", "summarizing", "cancelling"];
const PAGE_SIZE = 8;

interface Props {
  onUnauthorized: () => void;
}

export default function DocumentsPage({ onUnauthorized }: Props) {
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [subjectId, setSubjectId] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [detail, setDetail] = useState<DocumentDetail | null>(null);
  const modalCloseButton = useRef<HTMLButtonElement>(null);
  const [error, setError] = useState("");
  const [summary, setSummary] = useState<SummaryResult | null>(null);
  const [dragging, setDragging] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const [savingId, setSavingId] = useState<number | null>(null);
  const [notice, setNotice] = useState<{ text: string; url: string | null } | null>(null);
  const [currentPage, setCurrentPage] = useState(1);

  const handleError = (e: unknown) => {
    if (e instanceof ApiError && e.status === 401) {
      onUnauthorized();
      return;
    }
    setError(e instanceof Error ? e.message : "요청을 처리하지 못했습니다.");
  };

  const loadDocuments = async () => {
    try {
      setDocuments(await api<DocumentItem[]>("/documents"));
    } catch (e) {
      handleError(e);
    }
  };

  useEffect(() => {
    (async () => {
      try {
        const nextSubjects = await api<Subject[]>("/subjects");
        setSubjects(nextSubjects);
        if (nextSubjects.length > 0) setSubjectId(String(nextSubjects[0].id));
        await loadDocuments();
      } catch (e) {
        handleError(e);
      }
    })();
  }, []);

  const inProgress = documents.some((document) => BUSY_STATUSES.includes(document.status));
  useEffect(() => {
    if (!inProgress) return;
    const timer = setTimeout(loadDocuments, 2000);
    return () => clearTimeout(timer);
  }, [inProgress, documents]);

  const pageCount = Math.ceil(documents.length / PAGE_SIZE);
  const visiblePage = Math.min(currentPage, Math.max(pageCount, 1));
  const pageDocuments = documents.slice((visiblePage - 1) * PAGE_SIZE, visiblePage * PAGE_SIZE);

  const subjectName = (id: number) => subjects.find((subject) => subject.id === id)?.name ?? "과목";
  const chooseFile = (nextFile: File | null) => {
    if (nextFile && !nextFile.name.toLowerCase().endsWith(".pdf")) {
      setError("PDF 파일만 업로드할 수 있습니다.");
      return;
    }
    setError("");
    setFile(nextFile);
    if (fileInput.current) {
      const transfer = new DataTransfer();
      if (nextFile) transfer.items.add(nextFile);
      fileInput.current.files = transfer.files;
    }
  };

  const dropFile = (e: DragEvent<HTMLLabelElement>) => {
    e.preventDefault();
    setDragging(false);
    chooseFile(e.dataTransfer.files[0] ?? null);
  };

  const upload = async (e: SyntheticEvent<HTMLFormElement>) => {
    e.preventDefault();
    setError("");
    if (!file || !subjectId) return;

    const body = new FormData();
    body.append("subject_id", subjectId);
    body.append("file", file);
    try {
      await api("/documents", { method: "POST", body });
      setFile(null);
      if (fileInput.current) fileInput.current.value = "";
      await loadDocuments();
    } catch (e) {
      handleError(e);
    }
  };

  const view = async (id: number) => {
    setError("");
    try {
      setDetail(await api<DocumentDetail>(`/documents/${id}`));
      setSummary(null);
    } catch (e) {
      handleError(e);
    }
  };

  const remove = async (id: number) => {
    setError("");
    try {
      await api(`/documents/${id}`, { method: "DELETE" });
      await loadDocuments();
    } catch (e) {
      handleError(e);
    }
  };

  const summarize = async (id: number) => {
    setError("");
    try {
      await api(`/summaries/${id}`, { method: "POST" });
      setSummary(null);
      await loadDocuments();
    } catch (e) {
      handleError(e);
    }
  };

  const viewSummary = async (id: number) => {
    setError("");
    try {
      setSummary(await api<SummaryResult>(`/summaries/${id}`));
      setDetail(null);
    } catch (e) {
      handleError(e);
    }
  };

  const reextract = async (id: number) => {
    setError("");
    try {
      await api(`/documents/${id}/extract`, { method: "POST" });
      await loadDocuments();
    } catch (e) {
      handleError(e);
    }
  };

  const cancelSummary = async (id: number) => {
    setError("");
    try {
      await api(`/summaries/${id}/cancel`, { method: "POST" });
      await loadDocuments();
    } catch (e) {
      handleError(e);
    }
  };

  const saveToNotion = async (id: number) => {
    setError("");
    setNotice(null);
    setSavingId(id);
    try {
      const result = await api<SaveResult>(`/notion/documents/${id}`, { method: "POST" });
      setNotice({
        text: result.updated ? "Notion 노트를 갱신했습니다." : "Notion에 저장했습니다.",
        url: result.note_url,
      });
    } catch (e) {
      handleError(e);
    } finally {
      setSavingId(null);
    }
  };

  useEffect(() => {
    if (!detail && !summary) return;
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setDetail(null);
        setSummary(null);
      }
    };
    const previousOverflow = document.body.style.overflow;
    const previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    document.body.style.overflow = "hidden";
    window.addEventListener("keydown", closeOnEscape);
    modalCloseButton.current?.focus();
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener("keydown", closeOnEscape);
      previousFocus?.focus();
    };
  }, [detail, summary]);

  return (
    <section className="page-content">
      <div className="page-heading">
        <div>
          <p className="eyebrow">YOUR COURSE LIBRARY</p>
          <h1>강의 자료</h1>
          <p className="page-description">PDF를 올리면 텍스트를 추출하고 핵심 내용을 AI가 정리해 드려요.</p>
        </div>
        <div className="heading-summary"><span className="summary-dot summary-dot-purple" />내 라이브러리 <strong>{documents.length}개 자료</strong></div>
      </div>

      {error && <div className="alert alert-error" role="alert">{error}</div>}
      {notice && (
        <div className="alert alert-success" role="status">
          <span>{notice.text}</span>
          {notice.url && <a href={notice.url} target="_blank" rel="noreferrer">Notion에서 열기 <span aria-hidden="true">↗</span></a>}
        </div>
      )}

      <section className="panel upload-panel">
        <div className="panel-heading">
          <div>
            <h2>새 자료 추가</h2>
            <p>강의 과목을 선택하고 PDF 문서를 업로드하세요.</p>
          </div>
          <span className="form-step">↑</span>
        </div>
        {subjects.length === 0 ? (
          <div className="empty-inline">
            <span className="empty-icon">▦</span>
            <p>자료를 추가하려면 먼저 <strong>시간표에서 과목을 등록</strong>해 주세요.</p>
          </div>
        ) : (
          <form className="upload-form" onSubmit={upload}>
            <label className="field subject-field">
              <span>과목</span>
              <select value={subjectId} onChange={(e) => setSubjectId(e.target.value)}>
                {subjects.map((subject) => <option key={subject.id} value={subject.id}>{subject.name}</option>)}
              </select>
            </label>
            <label
              className={`upload-dropzone ${dragging ? "is-dragging" : ""} ${file ? "has-file" : ""}`}
              onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
              onDragLeave={() => setDragging(false)}
              onDrop={dropFile}
            >
              <input
                ref={fileInput}
                className="visually-hidden"
                type="file"
                accept="application/pdf,.pdf"
                onChange={(e) => chooseFile(e.target.files?.[0] ?? null)}
                required
              />
              <span className="upload-icon" aria-hidden="true">{file ? "✓" : "↑"}</span>
              <span className="upload-copy">
                <strong>{file ? file.name : "파일을 이곳에 끌어다 놓으세요"}</strong>
                <small>{file ? "업로드할 준비가 됐어요" : "또는 클릭해서 PDF 파일을 선택하세요"}</small>
              </span>
              <span className="button button-secondary browse-button">파일 선택</span>
            </label>
            <div className="upload-footer">
              <span className="file-hint"><span aria-hidden="true">ⓘ</span> PDF 파일만 업로드할 수 있습니다.</span>
              <button className="button button-primary" type="submit" disabled={!file || !subjectId}>
                자료 업로드 <span aria-hidden="true">↑</span>
              </button>
            </div>
          </form>
        )}
      </section>

      <section className="library-section">
        <div className="section-title-row">
          <div>
            <h2>내 자료</h2>
            <p>업로드한 문서와 처리 상태를 확인하세요.</p>
          </div>
          <span className="soft-badge">{documents.length}개</span>
        </div>
        {documents.length === 0 ? (
          <div className="panel empty-state library-empty">
            <span className="empty-icon">▤</span>
            <h3>아직 강의 자료가 없어요</h3>
            <p>첫 PDF를 업로드하면 이곳에서 추출과 요약 상태를 확인할 수 있어요.</p>
          </div>
        ) : (
          <div className="document-list">
            {pageDocuments.map((document) => {
              const busy = BUSY_STATUSES.includes(document.status);
              const progress = document.progress_total > 0
                ? Math.round((document.progress_done / document.progress_total) * 100)
                : 0;
              return (
                <article className="document-card" key={document.id}>
                  <div className="document-main">
                    <span className="pdf-icon" aria-hidden="true">PDF</span>
                    <div className="document-info">
                      <div className="document-title-row">
                        <h3 title={document.filename}>{document.filename}</h3>
                        <span className={`status-badge status-${document.status}`}>
                          {busy && <i className="status-spinner" aria-hidden="true" />}
                          {STATUS_LABEL[document.status]}
                        </span>
                      </div>
                      <div className="document-meta">
                        <span className="subject-tag">{subjectName(document.subject_id)}</span>
                        {document.page_count !== null && <span>{document.page_count}페이지</span>}
                        {document.created_at && <span>{new Date(document.created_at).toLocaleDateString("ko-KR")}</span>}
                      </div>
                      {document.status === "summarizing" && document.progress_total > 0 && (
                        <div className="progress-row">
                          <div className="progress-track"><span style={{ width: `${progress}%` }} /></div>
                          <small>{progress}%</small>
                        </div>
                      )}
                      {document.error_message && <p className="document-error">{document.error_message}</p>}
                    </div>
                  </div>
                  <div className="document-actions">
                    {!busy && document.page_count !== null && document.status !== "done" && (
                      <button
                        className="button button-primary button-small"
                        onClick={() => summarize(document.id)}
                      >
                        요약하기
                      </button>
                    )}
                    {document.status === "done" && (
                      <button
                        className="button button-primary button-small"
                        onClick={() => saveToNotion(document.id)}
                        disabled={savingId !== null}
                      >
                        {savingId === document.id ? "저장 중..." : "Notion에 저장"}
                      </button>
                    )}
                    {document.status === "summarizing" && (
                      <button className="button button-secondary button-small" onClick={() => cancelSummary(document.id)}>요약 중지</button>
                    )}
                    <details className="document-more">
                      <summary className="button button-secondary button-small">작업 더보기 <span aria-hidden="true">⌄</span></summary>
                      <div className="document-more-menu">
                        {!busy && document.page_count !== null && (
                          <button onClick={() => view(document.id)}>추출 텍스트 보기</button>
                        )}
                        {!busy && document.status === "done" && (
                          <>
                            <button onClick={() => viewSummary(document.id)}>요약 보기</button>
                            <button onClick={() => summarize(document.id)}>다시 요약하기</button>
                          </>
                        )}
                        {!busy && <button onClick={() => reextract(document.id)}>다시 추출하기</button>}
                        <button className="document-delete-action" onClick={() => remove(document.id)} disabled={busy}>자료 삭제</button>
                      </div>
                    </details>
                  </div>
                </article>
              );
            })}
          </div>
        )}
        {documents.length > PAGE_SIZE && (
          <nav className="pagination" aria-label="강의 자료 페이지">
            <span className="pagination-count">
              {(visiblePage - 1) * PAGE_SIZE + 1}–{Math.min(visiblePage * PAGE_SIZE, documents.length)} / {documents.length}
            </span>
            <div className="pagination-controls">
              <button
                className="button button-secondary button-small"
                type="button"
                onClick={() => setCurrentPage(Math.max(1, visiblePage - 1))}
                disabled={visiblePage === 1}
              >
                이전
              </button>
              <span className="pagination-current">{visiblePage} / {pageCount}</span>
              <button
                className="button button-secondary button-small"
                type="button"
                onClick={() => setCurrentPage(Math.min(pageCount, visiblePage + 1))}
                disabled={visiblePage === pageCount}
              >
                다음
              </button>
            </div>
          </nav>
        )}
      </section>

      {(detail || summary) && (
        <div
          className="content-modal-backdrop"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) {
              setDetail(null);
              setSummary(null);
            }
          }}
        >
          <section
            className="content-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="document-modal-title"
          >
            <header className="content-modal-header">
              <div>
                <p className="eyebrow">{detail ? "EXTRACTED CONTENT" : "AI STUDY NOTES"}</p>
                <h2 id="document-modal-title">{detail ? detail.filename : "AI 요약"}</h2>
              </div>
              <button
                ref={modalCloseButton}
                className="modal-close"
                type="button"
                aria-label="창 닫기"
                onClick={() => { setDetail(null); setSummary(null); }}
              >
                ×
              </button>
            </header>
            <div className="content-modal-body">
              {detail && (
                <div className="text-pages">
                  {detail.pages_text?.length ? detail.pages_text.map((text, index) => (
                    <article className="text-page" key={index}>
                      <h3>{index + 1}페이지{detail.table_pages?.includes(index + 1) ? " · 표 포함" : ""}</h3>
                      <pre>{text || "(추출된 텍스트가 없습니다)"}</pre>
                    </article>
                  )) : <p className="modal-empty">표시할 추출 텍스트가 없습니다.</p>}
                </div>
              )}
              {summary && (
                <>
                  <div className="alert alert-warning">AI 요약은 부정확할 수 있습니다. 숫자와 표는 반드시 원문과 확인하세요.</div>
                  <div className="summary-content">
                    <section><h3>전체 요약</h3><p>{summary.overview}</p></section>
                    <section>
                      <h3>목차별 핵심</h3>
                      <div className="summary-sections">
                        {summary.sections.map((item, index) => (
                          <article className="summary-section" key={index}>
                            <h4>{item.title}</h4>
                            <ul>{item.points.map((point, pointIndex) => <li key={pointIndex}>{point}</li>)}</ul>
                          </article>
                        ))}
                      </div>
                    </section>
                    <section>
                      <h3>주요 용어</h3>
                      <dl className="term-list">
                        {summary.terms.map((term, index) => (
                          <div key={index}><dt>{term.term}</dt><dd>{term.definition}</dd></div>
                        ))}
                      </dl>
                    </section>
                  </div>
                </>
              )}
            </div>
          </section>
        </div>
      )}
    </section>
  );
}
