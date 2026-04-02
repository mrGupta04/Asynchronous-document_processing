export type JobStatus = "queued" | "processing" | "completed" | "failed";

export interface Job {
  id: string;
  celery_task_id: string | null;
  status: JobStatus;
  stage: string;
  progress: number;
  attempt: number;
  error_message: string | null;
  created_at: string;
  updated_at: string;
  started_at: string | null;
  completed_at: string | null;
}

export interface DocumentRecord {
  id: string;
  filename: string;
  content_type: string | null;
  file_size: number;
  status: JobStatus;
  title: string | null;
  category: string | null;
  summary: string | null;
  extracted_output: Record<string, unknown> | null;
  reviewed_output: Record<string, unknown> | null;
  final_output: Record<string, unknown> | null;
  is_finalized: boolean;
  error_message: string | null;
  created_at: string;
  updated_at: string;
  finalized_at: string | null;
  latest_job: Job | null;
  jobs: Job[];
}

export interface ListDocumentsResponse {
  items: DocumentRecord[];
  total: number;
}

export interface ProgressEvent {
  event_type: string;
  timestamp: string;
  document_id: string;
  job_id: string;
  status: JobStatus;
  stage: string;
  progress: number;
  attempt: number;
  error_message: string | null;
}
