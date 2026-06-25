"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { downloadExport } from "@/lib/api";

type ExportFormat = "markdown" | "pdf";

/** Map a chosen format to the file extension the download should use. */
function fileExtension(format: ExportFormat): string {
  return format === "pdf" ? "pdf" : "md";
}

export default function ExportPage() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Export</h1>
        <p className="text-sm text-muted-foreground">
          Turn your achievements into documents you can share.
        </p>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <ResumeCard />
        <ReviewCard />
        <PromoPacketCard />
      </div>
    </div>
  );
}

/** A small labeled format picker shared by every export card. */
function FormatPicker({
  value,
  onChange,
}: {
  value: ExportFormat;
  onChange: (format: ExportFormat) => void;
}) {
  return (
    <select
      value={value}
      onChange={(event) => onChange(event.target.value as ExportFormat)}
      className="h-9 rounded-md border border-input bg-transparent px-3 text-sm"
    >
      <option value="markdown">Markdown</option>
      <option value="pdf">PDF</option>
    </select>
  );
}

function ResumeCard() {
  const [achievementIds, setAchievementIds] = useState("");
  const [tone, setTone] = useState("professional");
  const [format, setFormat] = useState<ExportFormat>("markdown");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleDownload() {
    setBusy(true);
    setError(null);
    try {
      // Parse the comma-separated id list into integers, dropping anything blank.
      const ids = achievementIds
        .split(",")
        .map((part) => parseInt(part.trim(), 10))
        .filter((id) => !Number.isNaN(id));

      await downloadExport(
        "/export/resume",
        { achievement_ids: ids, tone, format },
        `resume.${fileExtension(format)}`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Export failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Resume bullets</CardTitle>
        <CardDescription>
          Bullets from specific achievements, by id.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <Input
          placeholder="Achievement ids, e.g. 1, 4, 7"
          value={achievementIds}
          onChange={(event) => setAchievementIds(event.target.value)}
        />
        <Input
          placeholder="Tone"
          value={tone}
          onChange={(event) => setTone(event.target.value)}
        />
        <div className="flex items-center justify-between">
          <FormatPicker value={format} onChange={setFormat} />
          <Button onClick={handleDownload} disabled={busy || !achievementIds.trim()}>
            {busy ? "Generating…" : "Download"}
          </Button>
        </div>
        {error && <p className="text-sm text-destructive">{error}</p>}
      </CardContent>
    </Card>
  );
}

function ReviewCard() {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [format, setFormat] = useState<ExportFormat>("markdown");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleDownload() {
    setBusy(true);
    setError(null);
    try {
      await downloadExport(
        "/export/review",
        { start_date: startDate, end_date: endDate, format },
        `performance-review.${fileExtension(format)}`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Export failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Performance review</CardTitle>
        <CardDescription>A review narrative for a date range.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <Input
          type="date"
          value={startDate}
          onChange={(event) => setStartDate(event.target.value)}
        />
        <Input
          type="date"
          value={endDate}
          onChange={(event) => setEndDate(event.target.value)}
        />
        <div className="flex items-center justify-between">
          <FormatPicker value={format} onChange={setFormat} />
          <Button onClick={handleDownload} disabled={busy || !startDate || !endDate}>
            {busy ? "Generating…" : "Download"}
          </Button>
        </div>
        {error && <p className="text-sm text-destructive">{error}</p>}
      </CardContent>
    </Card>
  );
}

function PromoPacketCard() {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [format, setFormat] = useState<ExportFormat>("markdown");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleDownload() {
    setBusy(true);
    setError(null);
    try {
      await downloadExport(
        "/export/promo-packet",
        { start_date: startDate, end_date: endDate, format },
        `promotion-case.${fileExtension(format)}`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Export failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Promotion packet</CardTitle>
        <CardDescription>
          A promotion case organized by competency.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <Input
          type="date"
          value={startDate}
          onChange={(event) => setStartDate(event.target.value)}
        />
        <Input
          type="date"
          value={endDate}
          onChange={(event) => setEndDate(event.target.value)}
        />
        <div className="flex items-center justify-between">
          <FormatPicker value={format} onChange={setFormat} />
          <Button onClick={handleDownload} disabled={busy || !startDate || !endDate}>
            {busy ? "Generating…" : "Download"}
          </Button>
        </div>
        {error && <p className="text-sm text-destructive">{error}</p>}
      </CardContent>
    </Card>
  );
}
