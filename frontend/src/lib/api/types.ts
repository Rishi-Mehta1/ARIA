import type { components } from "@/lib/api/generated/schema"

export type UploadResponse = components["schemas"]["UploadResponse"]
export type DocumentStatus = components["schemas"]["DocumentStatus"]
export type DocumentType = components["schemas"]["DocumentType"]
export type DocumentStatusResponse = components["schemas"]["DocumentStatusResponse"]
export type DocumentListResponse = components["schemas"]["DocumentListResponse"]
export type IngestionSummary = components["schemas"]["IngestionSummary"]
export type URLIngestRequest = components["schemas"]["URLIngestRequest"]
export type PipelineResult = components["schemas"]["PipelineResult"]

export type ChatRequest = components["schemas"]["ChatRequest"]
export type SessionSummary = components["schemas"]["SessionSummary"]
export type SessionDetail = components["schemas"]["SessionDetail"]
export type SessionListResponse = components["schemas"]["SessionListResponse"]
export type SessionCreateRequest = components["schemas"]["SessionCreateRequest"]
export type SessionDeleteResponse = components["schemas"]["SessionDeleteResponse"]

export type ToolSchema = components["schemas"]["ToolSchema"]

export type RAGEndpointRequest = components["schemas"]["RAGEndpointRequest"]
export type RAGResponse = components["schemas"]["RAGResponse"]
export type CitedChunk = components["schemas"]["CitedChunk"]
export type ChunkResult = components["schemas"]["ChunkResult"]

export type ExploreRequest = components["schemas"]["ExploreRequest"]
export type ExploreResponse = components["schemas"]["ExploreResponse"]
export type GraphOverview = components["schemas"]["GraphOverview"]
export type VizGraph = components["schemas"]["VizGraph"]

export type GraphQueryRequest = components["schemas"]["GraphQueryRequest"]
export type GraphQueryResponse = components["schemas"]["GraphQueryResponse"]

export type StreamEventType =
  | "delta"
  | "tool_call"
  | "tool_result"
  | "final_answer"
  | "error"
  | "done"

export interface ChatStreamEvent {
  event_id?: string
  event_type: StreamEventType
  session_id?: string | null
  iteration?: number | null
  data: Record<string, unknown>
  created_at?: string
}
