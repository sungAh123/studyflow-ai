import { useEffect, useState, type ChangeEvent, type CSSProperties, type SyntheticEvent } from "react";
import { api, ApiError } from "./api";
import type { Day, Subject, Timetable, TimetableForm } from "./types";

const DAYS: Day[] = ["월", "화", "수", "목", "금", "토", "일"];
const COLORS = [
  { fill: "#e9efff", text: "#3659ad", edge: "#7894e5" },
  { fill: "#e4f5ef", text: "#24785b", edge: "#53b490" },
  { fill: "#fff1df", text: "#a66b19", edge: "#e9b65e" },
  { fill: "#f4eafd", text: "#8052a5", edge: "#b18bd2" },
  { fill: "#ffe9e8", text: "#ad514e", edge: "#e18b86" },
  { fill: "#e4f3f6", text: "#397785", edge: "#73b7c3" },
  { fill: "#fce9f2", text: "#a04b77", edge: "#d880a8" },
];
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
  color: (typeof COLORS)[number];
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
  const subjectColor = (id: number) => COLORS[(Math.abs(id) - 1) % COLORS.length];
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

  const set = (key: keyof TimetableForm) =>
    (e: ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
      setForm({ ...form, [key]: e.target.value });

  const validItems = timetables
    .map((item) => ({
      ...item,
      name: subjectName(item.subject_id) || "과목",
      start: minutes(item.start_time),
      end: minutes(item.end_time),
      color: subjectColor(item.subject_id),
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
          <h1>이번 주 시간표</h1>
          <p className="page-description">한 주의 수업을 한눈에 보고, 여유 있게 계획해 보세요.</p>
        </div>
        <div className="heading-summary"><span className="summary-dot" />이번 학기 <strong>{subjects.length}개 과목</strong></div>
      </div>

      {error && <div className="alert alert-error" role="alert">{error}</div>}

      <section className="panel timetable-panel" aria-label="주간 시간표">
        <div className="panel-heading">
          <div>
            <h2>주간 일정</h2>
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
                        backgroundColor: item.color.fill,
                        borderLeftColor: item.color.edge,
                        color: item.color.text,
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
        {subjects.length > 0 && (
          <div className="subject-legend">
            {subjects.map((subject) => {
              const color = subjectColor(subject.id);
              return <span key={subject.id}><i style={{ backgroundColor: color.edge }} />{subject.name}</span>;
            })}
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
    </section>
  );
}
