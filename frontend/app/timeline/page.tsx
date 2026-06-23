"use client";

import { useCallback, useEffect, useState } from "react";
import { Check, EyeOff, Pencil } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { api, type AchievementFilters } from "@/lib/api";
import { cn } from "@/lib/utils";
import type { Achievement, AchievementStatus } from "@/lib/types";

const ALL_STATUSES: AchievementStatus[] = ["draft", "approved", "hidden"];

export default function TimelinePage() {
  // Status is filtered on the client (the list endpoint takes a single status),
  // defaulting to the two the user usually reviews.
  const [selectedStatuses, setSelectedStatuses] = useState<Set<AchievementStatus>>(
    new Set(["draft", "approved"])
  );
  const [category, setCategory] = useState("");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [search, setSearch] = useState("");

  const [achievements, setAchievements] = useState<Achievement[]>([]);
  const [error, setError] = useState<string | null>(null);

  // Fetch achievements whenever a backend-side filter changes.
  const loadAchievements = useCallback(async () => {
    const filters: AchievementFilters = { limit: 200 };
    if (category) filters.category = category;
    if (startDate) filters.start_date = startDate;
    if (endDate) filters.end_date = endDate;
    if (search) filters.search = search;

    try {
      const page = await api.listAchievements(filters);
      // The list endpoint doesn't include evidence, so fetch each detail to get
      // the evidence + full narrative for the cards.
      const detailed = await Promise.all(
        page.items.map((item) => api.getAchievement(item.id))
      );
      setAchievements(detailed);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load achievements");
    }
  }, [category, startDate, endDate, search]);

  useEffect(() => {
    loadAchievements();
  }, [loadAchievements]);

  function toggleStatus(status: AchievementStatus) {
    setSelectedStatuses((current) => {
      const next = new Set(current);
      if (next.has(status)) {
        next.delete(status);
      } else {
        next.add(status);
      }
      return next;
    });
  }

  // Replace one achievement in local state after an edit/approve/hide.
  function applyUpdate(updated: Achievement) {
    setAchievements((current) =>
      current.map((item) => (item.id === updated.id ? { ...item, ...updated } : item))
    );
  }

  const visibleAchievements = achievements.filter((item) =>
    selectedStatuses.has(item.status)
  );

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Timeline</h1>
        <p className="text-sm text-muted-foreground">
          Flip through your achievements and shape them into a portfolio.
        </p>
      </div>

      {/* Filters */}
      <div className="space-y-3">
        <div className="flex flex-wrap gap-2">
          {ALL_STATUSES.map((status) => (
            <button
              key={status}
              onClick={() => toggleStatus(status)}
              className={cn(
                "rounded-full border px-3 py-1 text-xs capitalize transition-colors",
                selectedStatuses.has(status)
                  ? "border-primary bg-primary text-primary-foreground"
                  : "border-input text-muted-foreground hover:text-foreground"
              )}
            >
              {status}
            </button>
          ))}
        </div>
        <div className="grid gap-2 sm:grid-cols-4">
          <Input
            placeholder="Category"
            value={category}
            onChange={(event) => setCategory(event.target.value)}
          />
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
          <Input
            placeholder="Search…"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
        </div>
      </div>

      {error && <p className="text-sm text-destructive">{error}</p>}

      {/* Achievement cards */}
      <div className="space-y-4">
        {visibleAchievements.length === 0 && (
          <p className="text-sm text-muted-foreground">No achievements to show.</p>
        )}
        {visibleAchievements.map((achievement) => (
          <AchievementCard
            key={achievement.id}
            achievement={achievement}
            onUpdated={applyUpdate}
          />
        ))}
      </div>
    </div>
  );
}

/** Format a started/completed pair into a readable date range. */
function formatDateRange(startedAt: string | null, completedAt: string | null): string {
  const options: Intl.DateTimeFormatOptions = { month: "short", year: "numeric" };
  const start = startedAt ? new Date(startedAt).toLocaleDateString(undefined, options) : null;
  const end = completedAt ? new Date(completedAt).toLocaleDateString(undefined, options) : null;
  if (start && end) return `${start} – ${end}`;
  return end || start || "No dates";
}

function AchievementCard({
  achievement,
  onUpdated,
}: {
  achievement: Achievement;
  onUpdated: (updated: Achievement) => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);

  // Edit-form state, seeded from the achievement.
  const [title, setTitle] = useState(achievement.title);
  const [narrative, setNarrative] = useState(achievement.narrative);
  const [category, setCategory] = useState(achievement.category);
  const [skillsInput, setSkillsInput] = useState(achievement.skills.join(", "));

  async function saveEdits() {
    setBusy(true);
    try {
      const skills = skillsInput
        .split(",")
        .map((skill) => skill.trim())
        .filter((skill) => skill.length > 0);
      const updated = await api.updateAchievement(achievement.id, {
        title,
        narrative,
        category,
        skills,
      });
      onUpdated(updated);
      setEditing(false);
    } finally {
      setBusy(false);
    }
  }

  async function setStatus(action: "approve" | "hide") {
    setBusy(true);
    try {
      const updated =
        action === "approve"
          ? await api.approveAchievement(achievement.id)
          : await api.hideAchievement(achievement.id);
      onUpdated(updated);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardContent className="space-y-3 pt-6">
        {/* Header row: title + status, click to expand */}
        <div className="flex items-start gap-3">
          <button
            className="flex-1 text-left"
            onClick={() => setExpanded((value) => !value)}
          >
            <h3 className="font-medium leading-tight">{achievement.title}</h3>
            <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
              <Badge variant="secondary" className="capitalize">
                {achievement.category}
              </Badge>
              <span>{formatDateRange(achievement.started_at, achievement.completed_at)}</span>
              <span>· {achievement.evidence.length} evidence</span>
            </div>
          </button>
          <Badge
            variant={achievement.status === "approved" ? "default" : "outline"}
            className="capitalize"
          >
            {achievement.status}
          </Badge>
          <Button
            variant="ghost"
            size="icon"
            onClick={() => setEditing((value) => !value)}
            aria-label="Edit"
          >
            <Pencil />
          </Button>
        </div>

        {/* Skills chips */}
        <div className="flex flex-wrap gap-1.5">
          {achievement.skills.map((skill) => (
            <Badge key={skill} variant="outline" className="text-[11px]">
              {skill}
            </Badge>
          ))}
        </div>

        {/* Inline edit form */}
        {editing && (
          <div className="space-y-2 rounded-md border bg-muted/30 p-3">
            <Input value={title} onChange={(event) => setTitle(event.target.value)} />
            <Textarea
              value={narrative}
              onChange={(event) => setNarrative(event.target.value)}
              rows={4}
            />
            <div className="grid gap-2 sm:grid-cols-2">
              <Input
                placeholder="Category"
                value={category}
                onChange={(event) => setCategory(event.target.value)}
              />
              <Input
                placeholder="skills, comma, separated"
                value={skillsInput}
                onChange={(event) => setSkillsInput(event.target.value)}
              />
            </div>
            <div className="flex justify-end gap-2">
              <Button variant="ghost" size="sm" onClick={() => setEditing(false)}>
                Cancel
              </Button>
              <Button size="sm" onClick={saveEdits} disabled={busy}>
                Save
              </Button>
            </div>
          </div>
        )}

        {/* Expanded detail */}
        {expanded && !editing && (
          <div className="space-y-4 border-t pt-3 text-sm">
            <p className="whitespace-pre-line">{achievement.narrative}</p>
            {achievement.impact_summary && (
              <p className="text-muted-foreground">
                <span className="font-medium text-foreground">Impact: </span>
                {achievement.impact_summary}
              </p>
            )}

            {achievement.evidence.length > 0 && (
              <div>
                <p className="mb-1 font-medium">Evidence</p>
                <ul className="space-y-1">
                  {achievement.evidence.map((item) => (
                    <li key={item.evidence_link_id} className="text-muted-foreground">
                      <span className="mr-2 text-xs uppercase">{item.role}</span>
                      {item.content.length > 140
                        ? `${item.content.slice(0, 140)}…`
                        : item.content}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}

        {/* Approve / Hide actions */}
        <div className="flex justify-end gap-2 border-t pt-3">
          <Button
            variant="outline"
            size="sm"
            onClick={() => setStatus("approve")}
            disabled={busy || achievement.status === "approved"}
          >
            <Check /> Approve
          </Button>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => setStatus("hide")}
            disabled={busy || achievement.status === "hidden"}
          >
            <EyeOff /> Hide
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}
