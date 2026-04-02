import { DocumentRecord, Job, ListDocumentsResponse } from "./types";

const API_BASE = import.meta.env.VITE_API_BASE ?? "http://localhost:8000/api";
const WS_URL = import.meta.env.VITE_WS_URL ?? "ws://localhost:8000/ws/jobs";

async function apiRequest<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${url}`, init);
  if (!response.ok) {
    const errorText = await response.text();
    throw new Error(errorText || `Request failed: ${response.status}`);
  }
  return (await response.json()) as T;
}

export async function uploadDocuments(files: File[]): Promise<DocumentRecord[]> {
  const formData = new FormData();
  files.forEach((file) => formData.append("files", file));
  return apiRequest<DocumentRecord[]>("/documents/upload", {
    method: "POST",
    body: formData
  });
}

export async function listDocuments(params: {
  search?: string;
  status?: string;
  sort_by?: string;
  sort_order?: "asc" | "desc";
}): Promise<ListDocumentsResponse> {
  const searchParams = new URLSearchParams();
  if (params.search) searchParams.set("search", params.search);
  if (params.status) searchParams.set("status", params.status);
  if (params.sort_by) searchParams.set("sort_by", params.sort_by);
  if (params.sort_order) searchParams.set("sort_order", params.sort_order);

  return apiRequest<ListDocumentsResponse>(`/documents?${searchParams.toString()}`);
}

export async function getDocument(documentId: string): Promise<DocumentRecord> {
  return apiRequest<DocumentRecord>(`/documents/${documentId}`);
}

export async function retryDocument(documentId: string): Promise<Job> {
  return apiRequest<Job>(`/documents/${documentId}/retry`, { method: "POST" });
}

export async function saveReviewedOutput(
  documentId: string,
  reviewedOutput: Record<string, unknown>
): Promise<DocumentRecord> {
  return apiRequest<DocumentRecord>(`/documents/${documentId}/review`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ reviewed_output: reviewedOutput })
  });
}

export async function finalizeDocument(documentId: string): Promise<DocumentRecord> {
  return apiRequest<DocumentRecord>(`/documents/${documentId}/finalize`, { method: "POST" });
}

export function finalizedJsonExportUrl(): string {
  return `${API_BASE}/exports/finalized.json`;
}

export function finalizedCsvExportUrl(): string {
  return `${API_BASE}/exports/finalized.csv`;
}

export function getJobsWebSocketUrl(): string {
  return WS_URL;
}
