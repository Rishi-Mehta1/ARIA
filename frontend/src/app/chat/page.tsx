"use client"

import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import {
  Bot,
  CircleCheck,
  CircleDashed,
  CircleX,
  LoaderCircle,
  Plus,
  SendHorizonal,
  Trash2,
  User,
} from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Separator } from "@/components/ui/separator"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Textarea } from "@/components/ui/textarea"
import {
  createSession,
  deleteSession,
  getSession,
  listSessions,
  streamChat,
} from "@/lib/api/chat"
import { listDocuments } from "@/lib/api/ingest"
import type {
  ChatStreamEvent,
  ChunkResult,
  CitedChunk,
  DocumentStatusResponse,
  SessionSummary,
} from "@/lib/api/types"

type ToolStep = {
  id: string
  toolName: string
  status: "running" | "success" | "error"
  detail?: string
}

type ConversationMessage = {
  id: string
  role: "user" | "assistant"
  content: string
  createdAt: string
  steps: ToolStep[]
  citations: CitedChunk[]
  citationMap: Record<string, ChunkResult>
}

type CitationSelection = {
  messageId: string
  citationIndex: string
}

function createId() {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return crypto.randomUUID()
  }
  return `${Date.now()}-${Math.random().toString(16).slice(2)}`
}

function formatTime(timestamp: string): string {
  const parsed = new Date(timestamp)
  if (Number.isNaN(parsed.getTime())) {
    return ""
  }
  return parsed.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
}

function getStepLabel(toolName: string): string {
  if (toolName.includes("graph")) {
    return "Querying graph"
  }
  if (toolName.includes("rag") || toolName.includes("search")) {
    return "Searching knowledge"
  }
  return `Running ${toolName}`
}

function tryParseJson(value: string): unknown {
  try {
    return JSON.parse(value)
  } catch {
    return null
  }
}

function asRecord(value: unknown): Record<string, unknown> {
  return typeof value === "object" && value !== null ? (value as Record<string, unknown>) : {}
}

function isAbortLikeError(error: unknown): boolean {
  return error instanceof Error && error.name === "AbortError"
}

function parseJsonCandidates(raw: string): unknown[] {
  const candidates: unknown[] = []
  const trimmed = raw.trim()

  const direct = tryParseJson(trimmed)
  if (direct) {
    candidates.push(direct)
  }

  const fencedMatch = trimmed.match(/```(?:json)?\s*([\s\S]*?)```/i)
  if (fencedMatch?.[1]) {
    const fenced = tryParseJson(fencedMatch[1].trim())
    if (fenced) {
      candidates.push(fenced)
    }
  }

  const firstBrace = trimmed.indexOf("{")
  const lastBrace = trimmed.lastIndexOf("}")
  if (firstBrace >= 0 && lastBrace > firstBrace) {
    const slice = trimmed.slice(firstBrace, lastBrace + 1)
    const sliced = tryParseJson(slice)
    if (sliced) {
      candidates.push(sliced)
    }
  }

  return candidates
}

function normalizeCitedChunks(value: unknown): CitedChunk[] {
  if (!Array.isArray(value)) {
    return []
  }

  const output: CitedChunk[] = []
  for (const item of value) {
    const record = asRecord(item)
    if (typeof record.chunk_id !== "string" || typeof record.doc_id !== "string") {
      continue
    }

    output.push(item as CitedChunk)
  }

  return output
}

function normalizeCitationMap(value: unknown): Record<string, ChunkResult> {
  const payload = asRecord(value)
  const output: Record<string, ChunkResult> = {}

  for (const [key, entry] of Object.entries(payload)) {
    const record = asRecord(entry)
    if (typeof record.chunk_id !== "string" || typeof record.doc_id !== "string") {
      continue
    }

    output[key] = entry as ChunkResult
  }

  return output
}

function mergeCitations(current: CitedChunk[], incoming: CitedChunk[]): CitedChunk[] {
  if (incoming.length === 0) {
    return current
  }

  const seen = new Set(current.map((item) => `${item.citation_index}:${item.chunk_id}`))
  const merged = [...current]

  for (const item of incoming) {
    const key = `${item.citation_index}:${item.chunk_id}`
    if (seen.has(key)) {
      continue
    }
    seen.add(key)
    merged.push(item)
  }

  return merged
}

function updateToolStepStatus(
  steps: ToolStep[],
  toolCallId: string,
  toolName: string,
  status: ToolStep["status"],
  detail?: string
): ToolStep[] {
  const update = (step: ToolStep): ToolStep => ({
    ...step,
    status,
    detail,
  })

  if (toolCallId) {
    const hasMatch = steps.some((step) => step.id === toolCallId)
    if (hasMatch) {
      return steps.map((step) => (step.id === toolCallId ? update(step) : step))
    }
  }

  let fallbackPatched = false
  const withFallback = steps.map((step) => {
    if (!fallbackPatched && step.status === "running" && step.toolName === toolName) {
      fallbackPatched = true
      return update(step)
    }
    return step
  })

  if (fallbackPatched) {
    return withFallback
  }

  return [
    ...withFallback,
    {
      id: toolCallId || createId(),
      toolName,
      status,
      detail,
    },
  ]
}

function extractCitationPayload(rawResult: unknown): {
  sources: CitedChunk[]
  citationMap: Record<string, ChunkResult>
} | null {
  const candidates =
    typeof rawResult === "string" ? parseJsonCandidates(rawResult) : [rawResult]

  for (const candidate of candidates) {
    const payload = asRecord(candidate)
    const nestedData = asRecord(payload.data)

    const sources = normalizeCitedChunks(payload.sources ?? nestedData.sources)
    const citationMap = normalizeCitationMap(payload.citation_map ?? nestedData.citation_map)

    if (sources.length === 0 && Object.keys(citationMap).length === 0) {
      continue
    }

    return { sources, citationMap }
  }

  return null
}

function renderMessageWithCitationChips(
  text: string,
  onCitationClick: (citationIndex: string) => void
) {
  const parts = text.split(/(\[\d+\])/g)

  return parts.map((part, index) => {
    const match = part.match(/^\[(\d+)\]$/)
    if (!match) {
      return <span key={`${part}-${index}`}>{part}</span>
    }

    return (
      <button
        key={`citation-${match[1]}-${index}`}
        type="button"
        className="mx-0.5 rounded-full border px-2 py-0.5 text-xs hover:bg-muted"
        onClick={() => onCitationClick(match[1])}
      >
        [{match[1]}]
      </button>
    )
  })
}

export default function ChatPage() {
  const [sessions, setSessions] = useState<SessionSummary[]>([])
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null)
  const [messages, setMessages] = useState<ConversationMessage[]>([])
  const [draft, setDraft] = useState("")
  const [error, setError] = useState<string | null>(null)
  const [isStreaming, setIsStreaming] = useState(false)
  const [documents, setDocuments] = useState<DocumentStatusResponse[]>([])
  const [selectedDocId, setSelectedDocId] = useState<string>("all")
  const [selectedCitation, setSelectedCitation] = useState<CitationSelection | null>(null)

  const abortRef = useRef<AbortController | null>(null)

  const refreshSessions = useCallback(async () => {
    const result = await listSessions(100)
    setSessions(result.sessions)
    if (result.sessions.length === 0) {
      setActiveSessionId(null)
      return
    }

    if (!activeSessionId || !result.sessions.some((session) => session.session_id === activeSessionId)) {
      setActiveSessionId(result.sessions[0].session_id)
    }
  }, [activeSessionId])

  const refreshDocuments = useCallback(async () => {
    const result = await listDocuments({ page: 1, pageSize: 50, status: "completed" })
    setDocuments(result.documents)
  }, [])

  useEffect(() => {
    void Promise.all([refreshSessions(), refreshDocuments()]).catch((err) => {
      setError(err instanceof Error ? err.message : "Failed to load chat context")
    })
  }, [refreshDocuments, refreshSessions])

  const loadSessionMessages = useCallback(async (sessionId: string) => {
    const detail = await getSession(sessionId)
    const persistedMessages = detail.messages ?? []
    setSelectedCitation(null)

    setMessages(
      persistedMessages.map((item) => ({
        id: createId(),
        role: item.role === "assistant" ? "assistant" : "user",
        content: item.content,
        createdAt: item.created_at ?? new Date().toISOString(),
        steps: [],
        citations: [],
        citationMap: {},
      }))
    )
  }, [])

  useEffect(() => {
    if (!activeSessionId) {
      return
    }

    void loadSessionMessages(activeSessionId).catch((err) => {
      setError(err instanceof Error ? err.message : "Failed to load session history")
    })
  }, [activeSessionId, loadSessionMessages])

  useEffect(() => {
    return () => {
      abortRef.current?.abort()
      abortRef.current = null
    }
  }, [])

  const selectedCitationChunk = useMemo(() => {
    if (!selectedCitation) {
      return null
    }

    const message = messages.find((entry) => entry.id === selectedCitation.messageId)
    if (!message) {
      return null
    }

    return message.citationMap[selectedCitation.citationIndex] ?? null
  }, [messages, selectedCitation])

  const ensureSession = async (): Promise<string> => {
    if (activeSessionId) {
      return activeSessionId
    }

    const created = await createSession({})
    setActiveSessionId(created.session_id)
    await refreshSessions()
    return created.session_id
  }

  const updateAssistantMessage = useCallback(
    (assistantId: string, update: (current: ConversationMessage) => ConversationMessage) => {
      setMessages((current) => current.map((entry) => (entry.id === assistantId ? update(entry) : entry)))
    },
    []
  )

  const handleSend = async () => {
    const question = draft.trim()
    if (!question || isStreaming) {
      return
    }

    setDraft("")
    setError(null)
    setSelectedCitation(null)

    let sessionId = ""
    try {
      sessionId = await ensureSession()
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create a chat session")
      return
    }

    const userMessage: ConversationMessage = {
      id: createId(),
      role: "user",
      content: question,
      createdAt: new Date().toISOString(),
      steps: [],
      citations: [],
      citationMap: {},
    }

    const assistantId = createId()
    const assistantMessage: ConversationMessage = {
      id: assistantId,
      role: "assistant",
      content: "",
      createdAt: new Date().toISOString(),
      steps: [],
      citations: [],
      citationMap: {},
    }

    setMessages((current) => [...current, userMessage, assistantMessage])
    setIsStreaming(true)

    const abortController = new AbortController()
    abortRef.current = abortController

    try {
      await streamChat(
        {
          message: question,
          session_id: sessionId,
          max_iterations: 10,
          doc_filters:
            selectedDocId === "all"
              ? null
              : {
                  doc_ids: [selectedDocId],
                },
        },
        (event: ChatStreamEvent) => {
          updateAssistantMessage(assistantId, (current) => {
            if (event.event_type === "delta") {
              const delta = typeof event.data.delta === "string" ? event.data.delta : ""
              return {
                ...current,
                content: `${current.content}${delta}`,
              }
            }

            if (event.event_type === "tool_call") {
              const toolCallId =
                typeof event.data.tool_call_id === "string" ? event.data.tool_call_id : createId()
              const toolName = typeof event.data.tool_name === "string" ? event.data.tool_name : "tool"

              return {
                ...current,
                steps: [
                  ...current.steps,
                  {
                    id: toolCallId,
                    toolName,
                    status: "running",
                  },
                ],
              }
            }

            if (event.event_type === "tool_result") {
              const toolCallId = typeof event.data.tool_call_id === "string" ? event.data.tool_call_id : ""
              const toolName = typeof event.data.tool_name === "string" ? event.data.tool_name : "tool"
              const success = Boolean(event.data.success)
              const errorText = typeof event.data.error === "string" ? event.data.error : undefined

              const extracted =
                extractCitationPayload(event.data.result) ??
                extractCitationPayload(event.data)

              return {
                ...current,
                steps: updateToolStepStatus(
                  current.steps,
                  toolCallId,
                  toolName,
                  success ? "success" : "error",
                  success ? undefined : errorText
                ),
                citations: extracted
                  ? mergeCitations(current.citations, extracted.sources)
                  : current.citations,
                citationMap: extracted
                  ? { ...current.citationMap, ...extracted.citationMap }
                  : current.citationMap,
              }
            }

            if (event.event_type === "final_answer") {
              return {
                ...current,
                content:
                  typeof event.data.answer === "string" && event.data.answer.trim().length > 0
                    ? event.data.answer
                    : current.content,
              }
            }

            return current
          })

          if (event.event_type === "error") {
            const errorText = typeof event.data.error === "string" ? event.data.error : "Stream error"
            setError(errorText)
          }
        },
        abortController.signal
      )
    } catch (err) {
      if (isAbortLikeError(err)) {
        return
      }
      setError(err instanceof Error ? err.message : "Chat stream failed")
    } finally {
      setIsStreaming(false)
      abortRef.current = null
      await refreshSessions().catch(() => undefined)
    }
  }

  const handleNewSession = async () => {
    try {
      const created = await createSession({})
      setActiveSessionId(created.session_id)
      setMessages([])
      setSelectedCitation(null)
      await refreshSessions()
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create session")
    }
  }

  const handleDeleteSession = async (sessionId: string) => {
    try {
      await deleteSession(sessionId)
      if (activeSessionId === sessionId) {
        setActiveSessionId(null)
        setMessages([])
        setSelectedCitation(null)
      }
      await refreshSessions()
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete session")
    }
  }

  const stopStream = () => {
    setError(null)
    abortRef.current?.abort()
    abortRef.current = null
    setIsStreaming(false)
  }

  return (
    <div className="grid gap-4 xl:grid-cols-[260px_1fr_340px]">
      <Card className="h-[calc(100vh-10rem)]">
        <CardHeader className="pb-3">
          <div className="flex items-center justify-between">
            <CardTitle>Sessions</CardTitle>
            <Button size="sm" variant="outline" onClick={() => void handleNewSession()}>
              <Plus className="size-4" /> New
            </Button>
          </div>
          <CardDescription>Persistent multi-turn memory per session.</CardDescription>
        </CardHeader>
        <CardContent className="h-[calc(100%-6rem)] p-0">
          <ScrollArea className="h-full px-3 pb-3">
            <div className="space-y-2">
              {sessions.map((session) => (
                <button
                  key={session.session_id}
                  type="button"
                  className={`w-full rounded-lg border p-3 text-left transition-colors ${
                    activeSessionId === session.session_id ? "border-primary bg-primary/10" : "hover:bg-muted"
                  }`}
                  onClick={() => setActiveSessionId(session.session_id)}
                >
                  <p className="truncate text-sm font-medium">{session.session_id}</p>
                  <p className="text-xs text-muted-foreground">
                    {session.message_count} messages · {session.approx_tokens} tokens
                  </p>
                  <Button
                    size="xs"
                    variant="ghost"
                    className="mt-2"
                    onClick={(event) => {
                      event.stopPropagation()
                      void handleDeleteSession(session.session_id)
                    }}
                  >
                    <Trash2 className="size-3" /> Delete
                  </Button>
                </button>
              ))}
            </div>
          </ScrollArea>
        </CardContent>
      </Card>

      <Card className="h-[calc(100vh-10rem)]">
        <CardHeader className="space-y-3 pb-3">
          <div>
            <CardTitle>Streaming Chat</CardTitle>
            <CardDescription>Live tool events and token stream from /api/v1/chat.</CardDescription>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Select value={selectedDocId} onValueChange={(value) => setSelectedDocId(value ?? "all")}>
              <SelectTrigger className="w-[280px]">
                <SelectValue placeholder="Scope to a document (optional)" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All documents</SelectItem>
                {documents.map((doc) => (
                  <SelectItem key={doc.doc_id} value={doc.doc_id}>
                    {doc.filename}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>

            {isStreaming ? (
              <Button variant="outline" onClick={stopStream}>
                Stop Stream
              </Button>
            ) : null}
          </div>
        </CardHeader>

        <Separator />

        <CardContent className="grid h-[calc(100%-9rem)] grid-rows-[1fr_auto] gap-3 p-3">
          <ScrollArea className="rounded-xl border bg-muted/20 px-3 py-3">
            <div className="space-y-4">
              {messages.map((message) => (
                <div key={message.id} className="space-y-2">
                  <div className="flex items-center gap-2">
                    <Badge variant={message.role === "assistant" ? "default" : "secondary"}>
                      {message.role === "assistant" ? <Bot className="size-3" /> : <User className="size-3" />}
                      {message.role}
                    </Badge>
                    <span className="text-xs text-muted-foreground">{formatTime(message.createdAt)}</span>
                  </div>

                  <p className="whitespace-pre-wrap text-sm leading-6">
                    {renderMessageWithCitationChips(message.content, (citationIndex) => {
                      setSelectedCitation({ messageId: message.id, citationIndex })
                    })}
                  </p>

                  {message.steps.length > 0 ? (
                    <div className="space-y-1 rounded-lg border bg-card/80 p-2">
                      {message.steps.map((step) => (
                        <div key={step.id} className="flex items-center gap-2 text-xs text-muted-foreground">
                          {step.status === "running" ? (
                            <CircleDashed className="size-3 animate-spin" />
                          ) : step.status === "success" ? (
                            <CircleCheck className="size-3 text-emerald-600" />
                          ) : (
                            <CircleX className="size-3 text-destructive" />
                          )}
                          <span>{getStepLabel(step.toolName)}</span>
                          {step.detail ? <span className="text-destructive">{step.detail}</span> : null}
                        </div>
                      ))}
                    </div>
                  ) : null}
                </div>
              ))}
            </div>
          </ScrollArea>

          <div className="space-y-2">
            <Textarea
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey) {
                  event.preventDefault()
                  void handleSend()
                }
              }}
              placeholder="Ask ARIA a question. Tool-call steps will appear inline while the answer streams."
              rows={4}
            />
            <div className="flex items-center justify-between">
              <p className="text-xs text-muted-foreground">
                {isStreaming ? "Streaming response..." : "Press send to stream over SSE"}
              </p>
              <Button onClick={() => void handleSend()} disabled={isStreaming || draft.trim().length === 0}>
                {isStreaming ? <LoaderCircle className="size-4 animate-spin" /> : <SendHorizonal className="size-4" />}
                Send
              </Button>
            </div>
            {error ? <p className="text-sm text-destructive">{error}</p> : null}
          </div>
        </CardContent>
      </Card>

      <Card className="h-[calc(100vh-10rem)]">
        <CardHeader>
          <CardTitle>Citations & Sources</CardTitle>
          <CardDescription>
            Click citation chips like [1] in assistant messages to inspect source chunks.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          {!selectedCitation ? (
            <p className="text-sm text-muted-foreground">No citation selected yet.</p>
          ) : null}

          {selectedCitation && !selectedCitationChunk ? (
            <p className="text-sm text-muted-foreground">
              Citation metadata was not available in the latest tool result payload.
            </p>
          ) : null}

          {selectedCitationChunk ? (
            <div className="space-y-3 rounded-xl border bg-muted/20 p-3 text-sm">
              <div className="flex items-center justify-between gap-2">
                <Badge variant="outline">Citation [{selectedCitation?.citationIndex ?? "?"}]</Badge>
                <Badge>{selectedCitationChunk.doc_type ?? "unknown"}</Badge>
              </div>

              <p className="font-medium">{selectedCitationChunk.filename ?? "Unknown file"}</p>
              {selectedCitationChunk.source_url ? (
                <a
                  href={selectedCitationChunk.source_url}
                  target="_blank"
                  rel="noreferrer"
                  className="text-xs text-primary underline-offset-4 hover:underline"
                >
                  Open source URL
                </a>
              ) : null}

              <p className="rounded-lg border bg-background p-3 leading-6">{selectedCitationChunk.text}</p>

              <div className="grid grid-cols-2 gap-2 text-xs text-muted-foreground">
                <span>Chunk: {selectedCitationChunk.chunk_id}</span>
                <span>Score: {selectedCitationChunk.score.toFixed(3)}</span>
                <span>Span start: {selectedCitationChunk.char_start}</span>
                <span>Span end: {selectedCitationChunk.char_end}</span>
              </div>
            </div>
          ) : null}
        </CardContent>
      </Card>
    </div>
  )
}
