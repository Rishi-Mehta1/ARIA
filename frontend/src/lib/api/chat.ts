import { createParser, type EventSourceMessage } from "eventsource-parser"

import { ApiError, apiRequest } from "@/lib/api/http"
import { toApiUrl } from "@/lib/env"
import type {
  ChatRequest,
  ChatStreamEvent,
  SessionCreateRequest,
  SessionDeleteResponse,
  SessionDetail,
  SessionListResponse,
  StreamEventType,
} from "@/lib/api/types"

export async function createSession(payload: SessionCreateRequest = {}): Promise<SessionDetail> {
  return apiRequest<SessionDetail>("/api/v1/chat/sessions", {
    method: "POST",
    body: payload,
  })
}

export async function listSessions(limit = 50): Promise<SessionListResponse> {
  return apiRequest<SessionListResponse>("/api/v1/chat/sessions", {
    query: { limit },
  })
}

export async function getSession(sessionId: string): Promise<SessionDetail> {
  return apiRequest<SessionDetail>(`/api/v1/chat/sessions/${sessionId}`)
}

export async function deleteSession(sessionId: string): Promise<SessionDeleteResponse> {
  return apiRequest<SessionDeleteResponse>(`/api/v1/chat/sessions/${sessionId}`, {
    method: "DELETE",
  })
}

function normalizeEventType(rawType: string | undefined): StreamEventType {
  switch (rawType) {
    case "tool_call":
    case "tool_result":
    case "delta":
    case "final_answer":
    case "error":
    case "done":
      return rawType
    default:
      return "delta"
  }
}

function asRecord(value: unknown): Record<string, unknown> {
  return typeof value === "object" && value !== null ? (value as Record<string, unknown>) : {}
}

function eventFromMessage(message: EventSourceMessage): ChatStreamEvent {
  let parsedData: unknown = {}
  if (message.data && message.data.trim().length > 0) {
    try {
      parsedData = JSON.parse(message.data)
    } catch {
      parsedData = { data: { raw: message.data } }
    }
  }

  const payload = asRecord(parsedData)
  const payloadData = asRecord(payload.data)

  return {
    event_id: typeof payload.event_id === "string" ? payload.event_id : undefined,
    event_type: normalizeEventType(message.event ?? (payload.event_type as string | undefined)),
    session_id: typeof payload.session_id === "string" ? payload.session_id : null,
    iteration: typeof payload.iteration === "number" ? payload.iteration : null,
    data: payloadData,
    created_at: typeof payload.created_at === "string" ? payload.created_at : undefined,
  }
}

async function throwStreamError(response: Response): Promise<never> {
  const contentType = response.headers.get("content-type") ?? ""
  const detail = contentType.includes("application/json") ? await response.json() : await response.text()
  throw new ApiError(response.status, detail)
}

export async function streamChat(
  payload: ChatRequest,
  onEvent: (event: ChatStreamEvent) => void,
  signal?: AbortSignal
): Promise<void> {
  const response = await fetch(toApiUrl("/api/v1/chat/"), {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
    },
    body: JSON.stringify(payload),
    signal,
  })

  if (!response.ok) {
    await throwStreamError(response)
  }

  if (!response.body) {
    throw new Error("Chat stream response did not include a readable body")
  }

  let doneReceived = false

  const parser = createParser({
    onEvent(message) {
      if (!message.event && (!message.data || message.data.trim().length === 0)) {
        return
      }

      const event = eventFromMessage(message)
      onEvent(event)

      if (event.event_type === "done") {
        doneReceived = true
      }
    },
  })

  const reader = response.body.getReader()
  const decoder = new TextDecoder()

  while (!doneReceived) {
    const { done, value } = await reader.read()
    if (done) {
      break
    }

    parser.feed(decoder.decode(value, { stream: true }))

    if (doneReceived) {
      await reader.cancel().catch(() => undefined)
      break
    }
  }

  parser.feed(decoder.decode())
}
