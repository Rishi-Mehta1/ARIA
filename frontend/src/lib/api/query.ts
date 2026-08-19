import { apiRequest } from "@/lib/api/http"
import type { GraphQueryRequest, GraphQueryResponse, RAGEndpointRequest, RAGResponse } from "@/lib/api/types"

export async function ragSearch(payload: RAGEndpointRequest): Promise<RAGResponse> {
  return apiRequest<RAGResponse>("/api/v1/query/rag", {
    method: "POST",
    body: payload,
  })
}

export async function graphQuery(payload: GraphQueryRequest): Promise<GraphQueryResponse> {
  return apiRequest<GraphQueryResponse>("/api/v1/query/graph", {
    method: "POST",
    body: payload,
  })
}
