import { useEffect, useState, type ChangeEvent, type CSSProperties, type SyntheticEvent } from "react";
import { api, ApiError } from "./api";
import type { Day, Subject, SubjectDeleteResult, Timetable, TimetableForm } from "./types";

const DAYS: Day[] = ["월", "화", "수", "목", "금", "토", "일"];
const EMPTY: TimetableForm = {
  subject_name: "",
  day: "월",
  start_time: "09:00",
  end_time: "10:30",
};

interface Props {
  onUnauthorized: () => void;
}

interface PositionedClass extends Timetable {
  name: string;
  start: number;
  end: number;
  lane: number;
  laneCount: number;
}

const minutes = (time: string) => {
  const [hours, mins] = time.split(":").map(Number);
  return hours * 60 + mins;
};

export default function TimetablePage({ onUnauthorized }: Props) {
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [timetables, setTimetables] = useState<Timetable[]>([]);
  const [form, setForm] = useState<TimetableForm>(EMPTY);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [subjectToDelete, setSubjectToDelete] = useState<Subject | null>(null);
  const [moveDocumentsTo, setMoveDocumentsTo] = useState("");
  const [deletingSubject, setDeletingSubject] = useState(false);
  const [notice, setNotice] = useState("");

  const handleError = (e: unknown) => {
    if (e instanceof ApiError && e.status === 401) {
      onUnauthorized();
      return;
    }
    setError(e instanceof Error ? e.message : "요청을 처리하지 못했습니다.");
  };

  const load = async () => {
    try {
      const [nextSubjects, nextTimetables] = await Promise.all([
        api<Subject[]>("/subjects"),
        api<Timetable[]>("/timetables"),
      ]);
      setSubjects(nextSubjects);
      setTimetables(nextTimetables);
    } catch (e) {
      handleError(e);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const subjectName = (id: number) => subjects.find((subject) => subject.id === id)?.name ?? "";
  const startEdit = (item: Timetable) => {
    setEditingId(item.id);
    setForm({
      subject_name: subjectName(item.subject_id),
      day: item.day,
      start_time: item.start_time,
      end_time: item.end_time,
    });
  };

  const cancelEdit = () => {
    setEditingId(null);
    setForm(EMPTY);
  };

  const submit = async (e: SyntheticEvent<HTMLFormElement>) => {
    e.preventDefault();
    setError("");
    if (form.end_time <= form.start_time) {
      setError("종료 시간은 시작 시간보다 늦어야 합니다.");
      return;
    }
    try {
      if (editingId === null) {
        await api("/timetables", { method: "POST", body: JSON.stringify(form) });
        setForm({ ...EMPTY, day: form.day });
      } else {
        await api(`/timetables/${editingId}`, {
          method: "PUT",
          body: JSON.stringify(form),
        });
        cancelEdit();
      }
      await load();
    } catch (e) {
      handleError(e);
    }
  };

  const remove = async (id: number) => {
    setError("");
    try {
      await api(`/timetables/${id}`, { method: "DELETE" });
      if (editingId === id) cancelEdit();
      await load();
    } catch (e) {
      handleError(e);
    }
  };

  const confirmDeleteSubject = async () => {
    if (!subjectToDelete) return;
    setError("");
    setNotice("");
    setDeletingSubject(true);
    try {
      const query = moveDocumentsTo
        ? `?move_to=${encodeURIComponent(moveDocumentsTo)}`
        : "";
      const result = await api<SubjectDeleteResult>(
        `/subjects/${subjectToDelete.id}${query}`,
        { method: "DELETE" },
      );
      if (editingId !== null && timetables.some(
        (item) => item.id === editingId && item.subject_id === subjectToDelete.id,
      )) {
        cancelEdit();
      }
      setSubjectToDelete(null);
      setMoveDocumentsTo("");
      setNotice(
        result.moved_documents > 0
          ? `${subjectToDelete.name} 과목을 삭제하고 자료 ${result.moved_documents}개를 다른 과목으로 옮겼습니다.`
          : result.deleted_documents > 0
            ? `${subjectToDelete.name} 과목과 자료 ${result.deleted_documents}개를 삭제했습니다.`
            : `${subjectToDelete.name} 과목을 삭제했습니다.`,
      );
      await load();
    } catch (e) {
      handleError(e);
    } finally {
      setDeletingSubject(false);
    }
  };

  const openDeleteSubject = (subject: Subject) => {
    setError("");
    setMoveDocumentsTo("");
    setSubjectToDelete(subject);
  };

  const set = (key: keyof TimetableForm) =>
    (e: ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
      setForm({ ...form, [key]: e.target.value });

  const validItems = timetables
    .map((item) => ({
      ...item,
      name: subjectName(item.subject_id) || "과목",
      start: minutes(item.start_time),
      end: minutes(item.end_time),
    }))
    .filter((item) => item.end > item.start);
  const minHour = validItems.length ? Math.max(0, Math.min(8, Math.floor(Math.min(...validItems.map((item) => item.start)) / 60))) : 8;
  const maxHour = validItems.length ? Math.min(24, Math.max(20, Math.ceil(Math.max(...validItems.map((item) => item.end)) / 60))) : 20;
  const hours = Array.from({ length: maxHour - minHour }, (_, index) => minHour + index);
  const gridHeight = hours.length * 64;

  return (
    <section className="page-content">
      <div className="page-heading">
        <div>
          <p className="eyebrow">MY LEARNING SPACE</p>
          <h1>시간표</h1>
          <p className="page-description">수업 일정을 한눈에 보고, 여유 있게 계획해 보세요.</p>
        </div>
      </div>

      {error && <div className="alert alert-error" role="alert">{error}</div>}
      {notice && <div className="alert alert-success" role="status">{notice}</div>}

      <section className="panel timetable-panel" aria-label="주간 시간표">
        <div className="panel-heading">
          <div>
            <h2>현재 시간표</h2>
            <p>요일별 수업 시간</p>
          </div>
          <span className="soft-badge">{timetables.length}개 수업</span>
        </div>
        {timetables.length === 0 ? (
          <div className="empty-state timetable-empty">
            <span className="empty-icon">▦</span>
            <h3>아직 등록된 수업이 없어요</h3>
            <p>아래에서 첫 수업을 추가해 시간표를 만들어 보세요.</p>
          </div>
        ) : (
          <div className="schedule-scroll">
            <div className="schedule-grid" style={{ minHeight: gridHeight + 48 }}>
              <div className="schedule-header schedule-time-header">시간</div>
              {DAYS.map((day) => (
                <div className="schedule-header" key={day}>
                  <span>{day}</span><small>{day === "일" ? "일" : "요일"}</small>
                </div>
              ))}
              <div className="schedule-time-axis" style={{ height: gridHeight }}>
                {hours.map((hour) => (
                  <span key={hour} style={{ top: (hour - minHour) * 64 - 8 }}>
                    {String(hour).padStart(2, "0")}:00
                  </span>
                ))}
              </div>
              {DAYS.map((day) => {
                const dayItems = validItems.filter((item) => item.day === day)
                  .sort((a, b) => a.start - b.start || a.end - b.end);
                const laneEnds: number[] = [];
                const positioned: PositionedClass[] = dayItems.map((item) => {
                  let lane = laneEnds.findIndex((end) => end <= item.start);
                  if (lane < 0) lane = laneEnds.length;
                  laneEnds[lane] = item.end;
                  return { ...item, lane, laneCount: 0 };
                });
                positioned.forEach((item) => {
                  item.laneCount = Math.max(1, laneEnds.length);
                });
                return (
                  <div className="schedule-day" key={day} style={{ height: gridHeight }}>
                    {positioned.map((item) => {
                      const blockStyle: CSSProperties = {
                        top: (item.start - minHour * 60) / 60 * 64 + 3,
                        height: Math.max(42, (item.end - item.start) / 60 * 64 - 6),
                        left: `calc(${item.lane * (100 / item.laneCount)}% + 3px)`,
                        width: `calc(${100 / item.laneCount}% - 6px)`,
                      };
                      return (
                        <article className="class-block" key={item.id} style={blockStyle}>
                          <strong>{item.name}</strong>
                          <span>{item.start_time} – {item.end_time}</span>
                          <div className="class-actions">
                            <button type="button" aria-label={`${item.name} 수정`} onClick={() => startEdit(item)}>수정</button>
                            <button type="button" aria-label={`${item.name} 삭제`} onClick={() => remove(item.id)}>삭제</button>
                          </div>
                        </article>
                      );
                    })}
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </section>

      <section className="panel subject-management">
        <div className="panel-heading">
          <div>
            <h2>과목 관리</h2>
            <p>시간표에 등록되지 않은 과목도 여기서 확인하고 삭제할 수 있어요.</p>
          </div>
          <span className="soft-badge">{subjects.length}개 과목</span>
        </div>
        {subjects.length === 0 ? (
          <p className="subject-empty">등록된 과목이 없습니다. 수업을 추가하면 과목이 만들어집니다.</p>
        ) : (
          <div className="subject-list">
            {subjects.map((subject) => (
              <article className="subject-row" key={subject.id}>
                <div className="subject-row-icon" aria-hidden="true">▤</div>
                <div className="subject-row-info">
                  <strong>{subject.name}</strong>
                  <span>{subject.timetable_count ?? 0}개 수업 <i>·</i> {subject.document_count ?? 0}개 자료</span>
                </div>
                <button
                  className="button button-danger-quiet button-small"
                  type="button"
                  onClick={() => openDeleteSubject(subject)}
                >
                  과목 삭제
                </button>
              </article>
            ))}
          </div>
        )}
      </section>

      <section className="panel form-panel">
        <div className="panel-heading">
          <div>
            <h2>{editingId === null ? "수업 추가" : "수업 수정"}</h2>
            <p>{editingId === null ? "수업 정보를 입력해 시간표에 추가하세요." : "변경할 내용을 입력해 주세요."}</p>
          </div>
          <span className="form-step">{editingId === null ? "＋" : "✎"}</span>
        </div>
        <form className="timetable-form" onSubmit={submit}>
          <label className="field">
            <span>과목명</span>
            <input placeholder="예: 자료구조" value={form.subject_name} onChange={set("subject_name")} required />
          </label>
          <label className="field">
            <span>요일</span>
            <select value={form.day} onChange={set("day")}>
              {DAYS.map((day) => <option key={day} value={day}>{day}요일</option>)}
            </select>
          </label>
          <label className="field">
            <span>시작 시간</span>
            <input type="time" value={form.start_time} onChange={set("start_time")} required />
          </label>
          <label className="field">
            <span>종료 시간</span>
            <input type="time" value={form.end_time} onChange={set("end_time")} required />
          </label>
          <div className="form-actions">
            <button className="button button-primary" type="submit">{editingId === null ? "수업 추가" : "변경 사항 저장"}</button>
            {editingId !== null && <button className="button button-secondary" type="button" onClick={cancelEdit}>취소</button>}
          </div>
        </form>
      </section>

      {subjectToDelete && (
        <div className="modal-backdrop" onMouseDown={(event) => {
          if (event.target === event.currentTarget && !deletingSubject) setSubjectToDelete(null);
        }}>
          <section className="subject-delete-dialog" role="dialog" aria-modal="true" aria-labelledby="delete-subject-title">
            <div className="dialog-icon" aria-hidden="true">!</div>
            <h2 id="delete-subject-title">과목을 삭제할까요?</h2>
            <p><strong>{subjectToDelete.name}</strong> 과목과 여기에 연결된 시간표가 삭제됩니다.</p>
            {(subjectToDelete.document_count ?? 0) > 0 ? (
              <>
                <label className="field dialog-field">
                  <span>연결된 자료 {subjectToDelete.document_count}개 처리</span>
                  <select value={moveDocumentsTo} onChange={(event) => setMoveDocumentsTo(event.target.value)}>
                    <option value="">자료도 함께 삭제</option>
                    {subjects.filter((subject) => subject.id !== subjectToDelete.id).map((subject) => (
                      <option key={subject.id} value={subject.id}>{subject.name}(으)로 이동</option>
                    ))}
                  </select>
                </label>
                {!moveDocumentsTo && (
                  <p className="dialog-warning">삭제된 자료와 업로드 파일은 복구할 수 없습니다.</p>
                )}
              </>
            ) : (
              <p className="dialog-warning">이 작업은 되돌릴 수 없습니다.</p>
            )}
            {error && <div className="alert alert-error" role="alert">{error}</div>}
            <div className="dialog-actions">
              <button className="button button-secondary" type="button" onClick={() => setSubjectToDelete(null)} disabled={deletingSubject}>
                취소
              </button>
              <button className="button button-destructive" type="button" onClick={confirmDeleteSubject} disabled={deletingSubject}>
                {deletingSubject
                  ? "처리 중..."
                  : moveDocumentsTo
                    ? "자료 이동 후 과목 삭제"
                    : (subjectToDelete.document_count ?? 0) > 0
                      ? "과목과 자료 삭제"
                      : "과목 삭제"}
              </button>
            </div>
          </section>
        </div>
      )}
    </section>
  );
}
