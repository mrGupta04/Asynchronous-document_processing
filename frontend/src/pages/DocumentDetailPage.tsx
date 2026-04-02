import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { finalizeDocument, getDocument, getJobsWebSocketUrl, saveReviewedOutput } from "../api";
import { DocumentRecord, ProgressEvent } from "../types";

interface ReviewFormState {
  title: string;
  category: string;
  summary: string;
  extracted_keywords: string;
  status: string;
}

function toReviewState(record: DocumentRecord): ReviewFormState {
  const source = (record.reviewed_output ?? record.extracted_output ?? {}) as Record<string, unknown>;
  const keywords = Array.isArray(source.extracted_keywords)
    ? (source.extracted_keywords as string[]).join(", ")
    : "";

  return {
    title: String(source.title ?? record.title ?? ""),
    category: String(source.category ?? record.category ?? ""),
    summary: String(source.summary ?? record.summary ?? ""),
    extracted_keywords: keywords,
    status: String(source.status ?? "ready_for_review")
  };
}

export default function DocumentDetailPage() {
  const { documentId } = useParams();
  const [document, setDocument] = useState<DocumentRecord | null>(null);
  const [formState, setFormState] = useState<ReviewFormState>({
    title: "",
    category: "",
    summary: "",
    extracted_keywords: "",
    status: "ready_for_review"
  });
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [finalizing, setFinalizing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  async function loadDocument() {
    if (!documentId) return;
    try {
      setLoading(true);
      setError(null);
      const data = await getDocument(documentId);
      setDocument(data);
      setFormState(toReviewState(data));
    } catch (fetchError) {
      setError(fetchError instanceof Error ? fetchError.message : "Failed to load document detail.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadDocument();
  }, [documentId]);

  useEffect(() => {
    if (!documentId) return;
    const ws = new WebSocket(getJobsWebSocketUrl());
    ws.onmessage = (event) => {
      try {
        const payload = JSON.parse(event.data) as ProgressEvent;
        if (payload.document_id !== documentId) return;
        setDocument((prev) =>
          prev
            ? {
                ...prev,
                status: payload.status,
                error_message: payload.error_message,
                latest_job: prev.latest_job
                  ? {
                      ...prev.latest_job,
                      status: payload.status,
                      stage: payload.stage,
                      progress: payload.progress,
                      attempt: payload.attempt,
                      updated_at: payload.timestamp,
                      error_message: payload.error_message
                    }
                  : null
              }
            : prev
        );
      } catch {
        // ignore
      }
    };
    return () => ws.close();
  }, [documentId]);

  const renderedOutput = useMemo(() => {
    if (!document) return "{}";
    return JSON.stringify(document.reviewed_output ?? document.extracted_output ?? {}, null, 2);
  }, [document]);

  async function onSaveReview() {
    if (!documentId || !document) return;
    try {
      setSaving(true);
      setError(null);
      setSuccess(null);

      const reviewedOutput = {
        ...(document.reviewed_output ?? document.extracted_output ?? {}),
        title: formState.title,
        category: formState.category,
        summary: formState.summary,
        extracted_keywords: formState.extracted_keywords
          .split(",")
          .map((value) => value.trim())
          .filter(Boolean),
        status: formState.status
      };
      const updated = await saveReviewedOutput(documentId, reviewedOutput);
      setDocument(updated);
      setFormState(toReviewState(updated));
      setSuccess("Reviewed output saved.");
    } catch (saveError) {
      setError(saveError instanceof Error ? saveError.message : "Failed to save reviewed output.");
    } finally {
      setSaving(false);
    }
  }

  async function onFinalize() {
    if (!documentId) return;
    try {
      setFinalizing(true);
      setError(null);
      setSuccess(null);
      const finalized = await finalizeDocument(documentId);
      setDocument(finalized);
      setSuccess("Document finalized successfully.");
    } catch (finalizeError) {
      setError(finalizeError instanceof Error ? finalizeError.message : "Failed to finalize document.");
    } finally {
      setFinalizing(false);
    }
  }

  if (loading) {
    return (
      <div className="page">
        <p>Loading...</p>
      </div>
    );
  }

  if (!document) {
    return (
      <div className="page">
        <p>Document not found.</p>
        <Link to="/">Back to dashboard</Link>
      </div>
    );
  }

  return (
    <div className="page">
      <div className="card">
        <div className="detail-header">
          <div>
            <h1>{document.filename}</h1>
            <p className="hint-text">Document ID: {document.id}</p>
          </div>
          <Link className="secondary-button" to="/">
            Back to Dashboard
          </Link>
        </div>

        <div className="meta-grid">
          <div>
            <strong>Status</strong>
            <p className={`status-chip status-${document.status}`}>{document.status}</p>
          </div>
          <div>
            <strong>Progress</strong>
            <p>{document.latest_job?.progress ?? 0}%</p>
          </div>
          <div>
            <strong>Current Stage</strong>
            <p>{document.latest_job?.stage ?? "-"}</p>
          </div>
          <div>
            <strong>Finalized</strong>
            <p>{document.is_finalized ? "Yes" : "No"}</p>
          </div>
        </div>

        {document.error_message && <p className="error-text">{document.error_message}</p>}
        {error && <p className="error-text">{error}</p>}
        {success && <p className="success-text">{success}</p>}
      </div>

      <section className="card">
        <h2>Review & Edit Extracted Output</h2>
        <div className="form-grid">
          <label>
            Title
            <input
              value={formState.title}
              onChange={(event) => setFormState((prev) => ({ ...prev, title: event.target.value }))}
            />
          </label>
          <label>
            Category
            <input
              value={formState.category}
              onChange={(event) => setFormState((prev) => ({ ...prev, category: event.target.value }))}
            />
          </label>
          <label className="full-width">
            Summary
            <textarea
              rows={4}
              value={formState.summary}
              onChange={(event) => setFormState((prev) => ({ ...prev, summary: event.target.value }))}
            />
          </label>
          <label className="full-width">
            Extracted Keywords (comma separated)
            <input
              value={formState.extracted_keywords}
              onChange={(event) =>
                setFormState((prev) => ({ ...prev, extracted_keywords: event.target.value }))
              }
            />
          </label>
          <label>
            Status
            <input
              value={formState.status}
              onChange={(event) => setFormState((prev) => ({ ...prev, status: event.target.value }))}
            />
          </label>
        </div>

        <div className="button-row">
          <button onClick={() => void onSaveReview()} disabled={saving}>
            {saving ? "Saving..." : "Save Reviewed Output"}
          </button>
          <button onClick={() => void onFinalize()} disabled={finalizing || document.is_finalized}>
            {finalizing ? "Finalizing..." : document.is_finalized ? "Finalized" : "Finalize"}
          </button>
        </div>
      </section>

      <section className="card">
        <h2>Structured Output Preview</h2>
        <pre className="json-preview">{renderedOutput}</pre>
      </section>
    </div>
  );
}
