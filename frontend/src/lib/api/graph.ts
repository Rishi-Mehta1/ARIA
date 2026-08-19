import { apiRequest } from "@/lib/api/http"
import type { ExploreRequest, ExploreResponse, GraphOverview, VizGraph } from "@/lib/api/types"

export async function getGraphOverview(): Promise<GraphOverview> {
  return apiRequest<GraphOverview>("/api/v1/graph/overview")
}

export async function exploreGraph(payload: ExploreRequest): Promise<ExploreResponse> {
  return apiRequest<ExploreResponse>("/api/v1/graph/explore", {
    method: "POST",
    body: payload,
  })
}

export async function exploreGraphByEntity(
  entityName: string,
  hopDepth = 1,
  limit = 100
): Promise<ExploreResponse> {
  return apiRequest<ExploreResponse>(`/api/v1/graph/explore/${encodeURIComponent(entityName)}`, {
    query: {
      hop_depth: hopDepth,
      limit,
    },
  })
}

export async function getPathViz(source: string, target: string, maxHops = 3): Promise<VizGraph> {
  return apiRequest<VizGraph>("/api/v1/graph/path-viz", {
    query: {
      source,
      target,
      max_hops: maxHops,
    },
  })
}
