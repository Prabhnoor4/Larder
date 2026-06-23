"use client";

import { useEffect, useState } from "react";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { api } from "@/lib/api";

interface Stats {
  entries: number;
  draft: number;
  approved: number;
  hidden: number;
}

export default function HomePage() {
  const [stats, setStats] = useState<Stats | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    // Fetch each count in parallel; we only need the totals.
    async function loadStats() {
      try {
        const [entries, draft, approved, hidden] = await Promise.all([
          api.listEntries({ limit: 1 }),
          api.listAchievements({ status: "draft", limit: 1 }),
          api.listAchievements({ status: "approved", limit: 1 }),
          api.listAchievements({ status: "hidden", limit: 1 }),
        ]);
        setStats({
          entries: entries.total,
          draft: draft.total,
          approved: approved.total,
          hidden: hidden.total,
        });
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load stats");
      }
    }
    loadStats();
  }, []);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Overview</h1>
        <p className="text-sm text-muted-foreground">
          A quick snapshot of your captured work.
        </p>
      </div>

      {error && (
        <p className="text-sm text-destructive">
          Couldn&apos;t reach the backend: {error}
        </p>
      )}

      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <StatCard label="Entries" value={stats?.entries} />
        <StatCard label="Draft" value={stats?.draft} />
        <StatCard label="Approved" value={stats?.approved} />
        <StatCard label="Hidden" value={stats?.hidden} />
      </div>
    </div>
  );
}

function StatCard({ label, value }: { label: string; value?: number }) {
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-sm font-medium text-muted-foreground">
          {label}
        </CardTitle>
      </CardHeader>
      <CardContent>
        {/* Show a dash until the value has loaded. */}
        <p className="text-3xl font-semibold">{value ?? "—"}</p>
      </CardContent>
    </Card>
  );
}
