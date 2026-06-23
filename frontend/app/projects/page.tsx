"use client";

import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import type { ProjectUpload } from "@/lib/types";

export default function ProjectsPage() {
  // The backend has no "list uploads" endpoint yet, so we track this session's
  // uploads locally.
  const [uploads, setUploads] = useState<ProjectUpload[]>([]);
  const [isDragging, setIsDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function uploadFile(file: File) {
    setUploading(true);
    setError(null);
    try {
      const upload = await api.uploadProject(file);
      setUploads((current) => [upload, ...current]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setUploading(false);
    }
  }

  function handleDrop(event: React.DragEvent) {
    event.preventDefault();
    setIsDragging(false);
    const file = event.dataTransfer.files[0];
    if (file) uploadFile(file);
  }

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Projects</h1>
        <p className="text-sm text-muted-foreground">
          Drop a project zip to extract a summary for the agent.
        </p>
      </div>

      {/* Drag-and-drop zone */}
      <label
        onDragOver={(event) => {
          event.preventDefault();
          setIsDragging(true);
        }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={handleDrop}
        className={cn(
          "flex h-40 cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed text-sm text-muted-foreground transition-colors",
          isDragging ? "border-primary bg-accent" : "border-input"
        )}
      >
        <input
          type="file"
          accept=".zip"
          className="hidden"
          onChange={(event) => {
            const file = event.target.files?.[0];
            if (file) uploadFile(file);
          }}
        />
        {uploading ? "Uploading…" : "Drag a .zip here, or click to choose"}
      </label>

      {error && <p className="text-sm text-destructive">{error}</p>}

      {/* Past uploads (this session) */}
      <div className="space-y-3">
        <h2 className="text-sm font-medium text-muted-foreground">Uploads</h2>
        {uploads.length === 0 && (
          <p className="text-sm text-muted-foreground">No uploads yet.</p>
        )}
        {uploads.map((upload) => (
          <UploadRow key={upload.id} upload={upload} />
        ))}
      </div>
    </div>
  );
}

function UploadRow({ upload }: { upload: ProjectUpload }) {
  const summary = upload.manifest_summary;
  // Show a few selected files as a preview of what the agent will read.
  const previewFiles = summary.selected_file_paths.slice(0, 5);

  return (
    <Card>
      <CardContent className="space-y-3 pt-6">
        <div className="flex items-center gap-2">
          <span className="font-medium">{upload.filename}</span>
          <Badge variant="secondary">{upload.status}</Badge>
          <span className="ml-auto text-xs text-muted-foreground">
            {summary.total_files} files
          </span>
        </div>

        {/* Category counts */}
        <div className="flex flex-wrap gap-2">
          {Object.entries(summary.file_categories).map(([category, count]) => (
            <Badge key={category} variant="outline">
              {category}: {count}
            </Badge>
          ))}
        </div>

        {/* Selected files preview */}
        {previewFiles.length > 0 && (
          <div className="text-xs text-muted-foreground">
            <p className="mb-1 font-medium">Selected files</p>
            <ul className="space-y-0.5">
              {previewFiles.map((path) => (
                <li key={path} className="font-mono">
                  {path}
                </li>
              ))}
            </ul>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
