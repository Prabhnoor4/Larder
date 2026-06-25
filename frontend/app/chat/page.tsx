"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, streamChat } from "@/lib/api";
import { cn } from "@/lib/utils";
import type { Citation, Conversation } from "@/lib/types";

// One message in the on-screen transcript.
interface UiMessage {
  role: "user" | "assistant";
  content: string;
  citations?: Citation[];
}

export default function ChatPage() {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState<number | null>(null);
  const [messages, setMessages] = useState<UiMessage[]>([]);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);

  // Keep the transcript scrolled to the latest message.
  const bottomRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  async function refreshConversations() {
    const list = await api.listConversations();
    setConversations(list.items);
  }

  useEffect(() => {
    refreshConversations().catch(() => {});
  }, []);

  async function openConversation(id: number) {
    setActiveId(id);
    const conversation = await api.getConversation(id);
    setMessages(
      conversation.messages
        .filter((message) => message.role === "user" || message.role === "assistant")
        .map((message) => ({
          role: message.role as "user" | "assistant",
          content: message.content,
        }))
    );
  }

  function startNewConversation() {
    setActiveId(null);
    setMessages([]);
    setInput("");
  }

  // Update the content/citations of the in-progress assistant message (the last one).
  function updateLastAssistant(update: (message: UiMessage) => UiMessage) {
    setMessages((current) => {
      const next = [...current];
      next[next.length - 1] = update(next[next.length - 1]);
      return next;
    });
  }

  async function handleSend() {
    const text = input.trim();
    if (!text || streaming) return;

    // Optimistically show the user message and an empty assistant bubble.
    setMessages((current) => [
      ...current,
      { role: "user", content: text },
      { role: "assistant", content: "" },
    ]);
    setInput("");
    setStreaming(true);

    try {
      await streamChat(text, activeId, {
        onStart: (conversationId) => setActiveId(conversationId),
        onContext: (achievements) =>
          updateLastAssistant((message) => ({ ...message, citations: achievements })),
        onToken: (token) =>
          updateLastAssistant((message) => ({
            ...message,
            content: message.content + token,
          })),
        onDone: () => refreshConversations().catch(() => {}),
      });
    } catch {
      updateLastAssistant((message) => ({
        ...message,
        content: message.content || "Sorry — something went wrong.",
      }));
    } finally {
      setStreaming(false);
    }
  }

  return (
    <div className="grid grid-cols-[220px_1fr] gap-6">
      {/* Sidebar: conversation list */}
      <aside className="space-y-3">
        <Button className="w-full" onClick={startNewConversation}>
          New conversation
        </Button>
        <div className="space-y-1">
          {conversations.map((conversation) => (
            <button
              key={conversation.id}
              onClick={() => openConversation(conversation.id)}
              className={cn(
                "w-full truncate rounded-md px-3 py-2 text-left text-sm transition-colors hover:bg-accent",
                activeId === conversation.id && "bg-accent font-medium"
              )}
            >
              {conversation.title || "Untitled"}
            </button>
          ))}
        </div>
      </aside>

      {/* Main chat panel */}
      <div className="flex h-[70vh] flex-col">
        <div className="flex-1 space-y-4 overflow-y-auto pr-2">
          {messages.length === 0 && (
            <p className="text-sm text-muted-foreground">
              Ask about your achievements, or have me draft something from them.
            </p>
          )}
          {messages.map((message, index) => (
            <MessageBubble key={index} message={message} />
          ))}
          <div ref={bottomRef} />
        </div>

        {/* Input */}
        <div className="mt-4 flex gap-2">
          <Input
            placeholder="Ask something…"
            value={input}
            onChange={(event) => setInput(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") handleSend();
            }}
          />
          <Button onClick={handleSend} disabled={streaming || !input.trim()}>
            Send
          </Button>
        </div>
      </div>
    </div>
  );
}

function MessageBubble({ message }: { message: UiMessage }) {
  const isUser = message.role === "user";
  return (
    <div className={cn("flex", isUser ? "justify-end" : "justify-start")}>
      <div
        className={cn(
          "max-w-[80%] rounded-xl px-4 py-2 text-sm",
          isUser ? "bg-primary text-primary-foreground" : "bg-muted"
        )}
      >
        {isUser ? (
          <p className="whitespace-pre-line">{message.content}</p>
        ) : (
          <div className="prose prose-sm max-w-none dark:prose-invert">
            {/* Render assistant markdown; show a cursor while it's still empty. */}
            {message.content ? (
              <ReactMarkdown>{message.content}</ReactMarkdown>
            ) : (
              <span className="text-muted-foreground">…</span>
            )}
          </div>
        )}

        {/* Citation cards for the achievements that grounded this answer. */}
        {message.citations && message.citations.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-2">
            {message.citations.map((citation) => (
              <Link key={citation.id} href="/timeline">
                <Badge variant="outline" className="cursor-pointer hover:bg-accent">
                  {citation.title}
                </Badge>
              </Link>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
