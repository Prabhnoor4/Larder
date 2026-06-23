"use client";

import { useEffect, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { api } from "@/lib/api";
import type { Entry } from "@/lib/types";

export default function EntriesPage() {
  const [content, setContent] = useState("");
  const [tagsInput, setTagsInput] = useState("");
  const [entries, setEntries] = useState<Entry[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [ingestMessage, setIngestMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Load recent entries on first render.
  useEffect(() => {
    api
      .listEntries({ limit: 25 })
      .then((page) => setEntries(page.items))
      .catch((err) => setError(err.message));
  }, []);

  // Turn the comma-separated tags field into a clean list of tags.
  function parseTags(raw: string): string[] {
    return raw
      .split(",")
      .map((tag) => tag.trim())
      .filter((tag) => tag.length > 0);
  }

  async function handleSubmit() {
    if (!content.trim()) return;
    setSubmitting(true);
    setError(null);

    const tags = parseTags(tagsInput);
    try {
      const created = await api.createEntry({ content, tags });
      // Optimistically show the new entry at the top right away.
      setEntries((current) => [created, ...current]);
      setContent("");
      setTagsInput("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save entry");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleTriggerIngestion() {
    setIngestMessage("Running ingestion…");
    try {
      const summary = await api.runIngestion();
      setIngestMessage(
        `Done: ${summary.achievements_created} achievement(s) from ` +
          `${summary.clusters_processed} cluster(s).`
      );
    } catch (err) {
      setIngestMessage(
        err instanceof Error ? `Ingestion failed: ${err.message}` : "Ingestion failed"
      );
    }
  }

  return (
    <div className="space-y-8">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Journal</h1>
          <p className="text-sm text-muted-foreground">
            Jot down what you worked on. Ingestion turns entries into achievements.
          </p>
        </div>
        <Button variant="outline" onClick={handleTriggerIngestion}>
          Trigger ingestion
        </Button>
      </div>

      {ingestMessage && (
        <p className="text-sm text-muted-foreground">{ingestMessage}</p>
      )}

      {/* New entry form */}
      <Card>
        <CardContent className="space-y-3 pt-6">
          <Textarea
            placeholder="What did you work on today?"
            value={content}
            onChange={(event) => setContent(event.target.value)}
            rows={4}
          />
          <Input
            placeholder="tags, comma, separated"
            value={tagsInput}
            onChange={(event) => setTagsInput(event.target.value)}
          />
          <div className="flex items-center justify-between">
            {error && <span className="text-sm text-destructive">{error}</span>}
            <Button
              className="ml-auto"
              onClick={handleSubmit}
              disabled={submitting || !content.trim()}
            >
              {submitting ? "Saving…" : "Save entry"}
            </Button>
          </div>
        </CardContent>
      </Card>

      {/* Recent entries */}
      <div className="space-y-3">
        <h2 className="text-sm font-medium text-muted-foreground">Recent entries</h2>
        {entries.length === 0 && (
          <p className="text-sm text-muted-foreground">No entries yet.</p>
        )}
        {entries.map((entry) => (
          <EntryRow key={entry.id} entry={entry} />
        ))}
      </div>
    </div>
  );
}

function EntryRow({ entry }: { entry: Entry }) {
  // Keep the list scannable by truncating long content.
  const preview =
    entry.content.length > 220 ? `${entry.content.slice(0, 220)}…` : entry.content;

  return (
    <Card>
      <CardContent className="space-y-2 pt-6">
        <p className="text-sm">{preview}</p>
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant="secondary">{entry.source}</Badge>
          {entry.tags.map((tag) => (
            <Badge key={tag} variant="outline">
              {tag}
            </Badge>
          ))}
          <span className="ml-auto text-xs text-muted-foreground">
            {entry.processed_at ? "Processed" : "Unprocessed"}
          </span>
        </div>
      </CardContent>
    </Card>
  );
}
