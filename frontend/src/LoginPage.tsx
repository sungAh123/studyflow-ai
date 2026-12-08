const MESSAGES: Record<string, string> = {
    denied: "Notion 로그인이 취소되었습니다.",
    failed: "로그인에 실패했습니다. 잠시 후 다시 시도해 주세요.",
};

export default function LoingPage() {
    const reason = new URLSearchParams(window.location.search).get("login_error");

    return (
    <main className="login-screen">
      <section className="login-card">
        <a className="brand login-brand" href="/" aria-label="StudyFlow AI">
          <span className="brand-mark">S</span>
          <span>studyflow<span className="brand-accent">.</span></span>
        </a>
        <div className="login-illustration" aria-hidden="true">✦</div>
        <p className="eyebrow">YOUR STUDY, IN FLOW</p>
        <h1>배움에만 집중하세요.</h1>
        <p className="login-copy">시간표부터 강의 자료 정리까지,<br />나만의 학습 흐름을 한곳에서 관리해요.</p>
        {reason && <p className="alert alert-error">{MESSAGES[reason] ?? "로그인 중 오류가 발생했습니다."}</p>}
        <a className="button button-primary login-button" href="/api/auth/notion/login">
          Notion으로 시작하기 <span aria-hidden="true">→</span>
        </a>
        <p className="login-note">Notion 계정으로 안전하게 로그인합니다.</p>
      </section>
    </main>
  );
}