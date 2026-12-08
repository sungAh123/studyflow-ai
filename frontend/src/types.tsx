export type Day = "월" | "화" | "수" | "목" | "금" | "토" | "일";
export type DocStatus =
  | "uploaded"
  | "extracting"
  | "extracted"
  | "summarizing"
  | "cancelling"
  | "done"
  | "failed";

export interface User {
  id: number;
  name: string | null;
  email: string | null;
  workspace_name: string | null;
}

export interface Subject {
  id: number;
  name: string;
  notion_page_id: string | null;
  timetable_count?: number;
  document_count?: number;
}

export interface SubjectDeleteResult {
  moved_documents: number;
  deleted_documents: number;
}

export interface Timetable {
  id: number;
  subject_id: number;
  day: Day;
  start_time: string;
  end_time: string;
}

export interface TimetableForm {
  subject_name: string;
  day: Day;
  start_time: string;
  end_time: string;
}

export interface DocumentItem {
  id: number;
  subject_id: number;
  filename: string;
  status: DocStatus;
  error_message: string | null;
  page_count: number | null;
  progress_done: number;
  progress_total: number;
  created_at: string;
}

export interface DocumentDetail extends DocumentItem {
  pages_text: string[] | null;
  table_pages: number[] | null;
}

export interface SummaryResult {
  id: number;
  document_id: number;
  overview: string;
  sections: { title: string; points: string[] }[];
  terms: { term: string; definition: string }[];
  created_at: string;
}

export interface NotionStatus {
  connected: boolean;
  workspace_name: string | null;
  parent_page_id: string | null;
  parent_page_title: string | null;
  parent_ok: boolean;
  message: string | null;
}

export interface NotionPage {
  id: string;
  title: string;
  url: string | null;
  parent_page_id?: string | null;
}

export interface SaveResult {
  note_page_id: string;
  note_url: string | null;
  subject_page_id: string;
  updated: boolean;
}
