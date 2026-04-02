import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  finalizedCsvExportUrl,
  finalizedJsonExportUrl,
  getJobsWebSocketUrl,
  listDocuments,
  retryDocument
} from "../api";
import UploadPanel from "../components/UploadPanel";
import { DocumentRecord, ProgressEvent } from "../types";

const STATUS_OPTIONS = ["all", "queued", "processing", "completed", "failed"] as const;

export default function DashboardPage() {
  const [documents, setDocuments] = useState<DocumentRecord[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<(typeof STATUS_OPTIONS)[number]>("all");
  const [sortBy, setSortBy] = useState("created_at");
  const [sortOrder, setSortOrder] = useState<"asc" | "desc">("desc");

  async function loadDocuments() {
    try {
      setLoading(true);
      setError(null);
      const response = await listDocuments({
        search: search || undefined,
        status: status === "all" ? undefined : status,
        sort_by: sortBy,
        sort_order: sortOrder
      });
      setDocuments(response.items);
      setTotal(response.total);
    } catch (fetchError) {
      setError(fetchError instanceof Error ? fetchError.message : "Failed to load documents.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadDocuments();
  }, [search, sortBy, sortOrder, status]);

  useEffect(() => {
    const ws = new WebSocket(getJobsWebSocketUrl());
    ws.onmessage = (event) => {
      try {
        const payload = JSON.parse(event.data) as ProgressEvent;
        if (!payload.document_id) return;
        setDocuments((prev) =>
          prev.map((document) =>
            document.id !== payload.document_id
              ? document
              : {
                  ...document,
                  status: payload.status,
                  error_message: payload.error_message,
                  latest_job: document.latest_job
                    ? {
                        ...document.latest_job,
                        status: payload.status,
                        stage: payload.stage,
                        progress: payload.progress,
                        attempt: payload.attempt,
                        error_message: payload.error_message,
                        updated_at: payload.timestamp,
                        completed_at:
                          payload.status === "completed" || payload.status === "failed"
                            ? payload.timestamp
                            : document.latest_job.completed_at
                      }
                    : null
                }
          )
        );
      } catch {
        // ignore malformed payloads
      }
    };
    return () => ws.close();
  }, []);

  async function onRetry(documentId: string) {
    try {
      await retryDocument(documentId);
      await loadDocuments();
    } catch (retryError) {
      setError(retryError instanceof Error ? retryError.message : "Retry failed.");
    }
  }

  const summaryText = useMemo(() => {
    if (loading) return "Loading documents...";
    return `${total} document(s)`;
  }, [loading, total]);

  return (
    <div className="page">
      <header className="page-header">
        <h1>Document Processing Dashboard</h1>
        <p>Upload files, track async processing, review outputs, and export finalized records.</p>
      </header>

      <UploadPanel
        onUploaded={(uploadedRecords) => {
          setDocuments((prev) => [...uploadedRecords, ...prev]);
          setTotal((prev) => prev + uploadedRecords.length);
        }}
      />

      <section className="card">
        <div className="toolbar">
          <input
            className="search-input"
            type="search"
            placeholder="Search filename/title/category..."
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
          <select value={status} onChange={(event) => setStatus(event.target.value as (typeof STATUS_OPTIONS)[number])}>
            {STATUS_OPTIONS.map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </select>
          <select value={sortBy} onChange={(event) => setSortBy(event.target.value)}>
            <option value="created_at">created_at</option>
            <option value="updated_at">updated_at</option>
            <option value="filename">filename</option>
            <option value="status">status</option>
            <option value="title">title</option>
            <option value="category">category</option>
          </select>
          <select value={sortOrder} onChange={(event) => setSortOrder(event.target.value as "asc" | "desc")}>
            <option value="desc">desc</option>
            <option value="asc">asc</option>
          </select>
          <a className="secondary-button" href={finalizedJsonExportUrl()} target="_blank" rel="noreferrer">
            Export JSON
          </a>
          <a className="secondary-button" href={finalizedCsvExportUrl()} target="_blank" rel="noreferrer">
            Export CSV
          </a>
        </div>

        <p className="hint-text">{summaryText}</p>
        {error && <p className="error-text">{error}</p>}

        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Filename</th>
                <th>Status</th>
                <th>Progress</th>
                <th>Stage</th>
                <th>Updated</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {documents.map((document) => (
                <tr key={document.id}>
                  <td>{document.filename}</td>
                  <td>
                    <span className={`status-chip status-${document.status}`}>{document.status}</span>
                  </td>
                  <td>{document.latest_job?.progress ?? 0}%</td>
                  <td>{document.latest_job?.stage ?? "-"}</td>
                  <td>{new Date(document.updated_at).toLocaleString()}</td>
                  <td className="actions-cell">
                    <Link className="primary-link" to={`/documents/${document.id}`}>
                      Review
                    </Link>
                    {document.status === "failed" && (
                      <button className="secondary-inline" onClick={() => void onRetry(document.id)}>
                        Retry
                      </button>
                    )}
                  </td>
                </tr>
              ))}
              {!loading && documents.length === 0 && (
                <tr>
                  <td colSpan={6}>No documents found.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
