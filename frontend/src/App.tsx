import { useEffect, useState } from "react";
import { api } from "./api";
import DocumentsPage from "./DocumentsPage";
import LoginPage from "./LoginPage";
import TimetablePage from "./TimetablePage";
import type { User } from "./types";
import NotionPage from "./NotionPage";

type Tab = "timetable" | "documents" | "notion";
 
export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [checking, setChecking] = useState(true);
  const [tab, setTab] = useState<Tab>("timetable");

  useEffect(() => {
    api<User>("/auth/me")
      .then(setUser)
      .catch(() => setUser(null))
      .finally(() => setChecking(false));
  }, []);

  const logout = async () => {
    await api("/auth/logout", { method: "POST" });
    setUser(null);
  };

  if (checking) return <main className="loading-screen">StudyFlow를 불러오는 중...</main>;
  if (!user) return <LoginPage />;

  const onUnauthorized = () => setUser(null);

  return (
    <div className="app-shell">
      <header className="topbar">
        <a className="brand" href="/" aria-label="StudyFlow AI 홈">
          <span className="brand-mark">S</span>
          <span>studyflow<span className="brand-accent">.</span></span>
        </a>
        <div className="account">
          <div className="account-avatar" aria-hidden="true">
            {(user.name ?? user.email ?? "U").slice(0, 1).toUpperCase()}
          </div>
          <div className="account-details">
            <span className="account-name">{user.name ?? user.email ?? "사용자"}</span>
            {user.workspace_name && <span className="account-workspace">{user.workspace_name}</span>}
          </div>
          <button className="button button-quiet" onClick={logout}>로그아웃</button>
        </div>
      </header>

      <main className="workspace">
        <nav className="main-nav" aria-label="주요 메뉴">
          <button className={`nav-item ${tab === "timetable" ? "is-active" : ""}`} onClick={() => setTab("timetable")}>
            <span className="nav-icon" aria-hidden="true">▦</span>시간표
          </button>
          <button className={`nav-item ${tab === "documents" ? "is-active" : ""}`} onClick={() => setTab("documents")}>
            <span className="nav-icon" aria-hidden="true">▤</span>강의 자료
          </button>
          <button className={`nav-item ${tab === "notion" ? "is-active" : ""}`} onClick={() => setTab("notion")}>
            <span className="nav-icon notion-icon" aria-hidden="true">N</span>Notion 연동
          </button>
        </nav>

        {tab === "timetable" && <TimetablePage onUnauthorized={onUnauthorized} />}
        {tab === "documents" && <DocumentsPage onUnauthorized={onUnauthorized} />}
        {tab === "notion" && <NotionPage onUnauthorized={onUnauthorized} />}
        <footer className="app-footer">오늘의 작은 집중이 내일의 성장을 만듭니다.</footer>
      </main>
    </div>
  );
}