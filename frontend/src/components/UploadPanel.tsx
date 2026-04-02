import { FormEvent, useState } from "react";
import { uploadDocuments } from "../api";
import { DocumentRecord } from "../types";

interface UploadPanelProps {
  onUploaded: (records: DocumentRecord[]) => void;
}

export default function UploadPanel({ onUploaded }: UploadPanelProps) {
  const [files, setFiles] = useState<File[]>([]);
  const [isUploading, setIsUploading] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleUpload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (files.length === 0) {
      setError("Select at least one file to upload.");
      return;
    }

    try {
      setError(null);
      setMessage(null);
      setIsUploading(true);
      const uploaded = await uploadDocuments(files);
      onUploaded(uploaded);
      setMessage(`${uploaded.length} document(s) uploaded and queued.`);
      setFiles([]);
      const input = event.currentTarget.querySelector("input[type='file']") as HTMLInputElement | null;
      if (input) input.value = "";
    } catch (uploadError) {
      setError(uploadError instanceof Error ? uploadError.message : "Upload failed.");
    } finally {
      setIsUploading(false);
    }
  }

  return (
    <section className="card">
      <h2>Upload Documents</h2>
      <form className="upload-form" onSubmit={handleUpload}>
        <input
          type="file"
          multiple
          onChange={(event) => setFiles(Array.from(event.target.files ?? []))}
          disabled={isUploading}
        />
        <button type="submit" disabled={isUploading}>
          {isUploading ? "Uploading..." : "Upload & Queue"}
        </button>
      </form>
      {message && <p className="success-text">{message}</p>}
      {error && <p className="error-text">{error}</p>}
    </section>
  );
}
