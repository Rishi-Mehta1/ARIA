"use client"

import { useEffect, useMemo, useState } from "react"
import {
  Background,
  Controls,
  MiniMap,
  ReactFlow,
  type Edge,
  type Node,
} from "@xyflow/react"
import { LoaderCircle, Network, Search } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { exploreGraphByEntity, getGraphOverview } from "@/lib/api/graph"
import { graphQuery } from "@/lib/api/query"
import type { GraphOverview, VizGraph } from "@/lib/api/types"

type GraphNodeData = {
  label: string
  entityType: string
  docCount: number
}

function createFallbackPosition(index: number) {
  const column = index % 4
  const row = Math.floor(index / 4)

  return {
    x: column * 220,
    y: row * 140,
  }
}

export default function GraphPage() {
  const [overview, setOverview] = useState<GraphOverview | null>(null)
  const [graph, setGraph] = useState<VizGraph | null>(null)
  const [entityQuery, setEntityQuery] = useState("")
  const [hopDepth, setHopDepth] = useState("1")
  const [error, setError] = useState<string | null>(null)
  const [isLoading, setIsLoading] = useState(false)
  const [queryResultSummary, setQueryResultSummary] = useState<string | null>(null)
  const stats = (overview?.stats ?? {}) as Record<string, number>
  const suggestedEntities = useMemo(() => {
    const entries = Array.isArray(overview?.top_entities) ? overview.top_entities : []
    return entries
      .map((entry) => {
        if (typeof entry.label === "string" && entry.label.length > 0) {
          return entry.label
        }
        return typeof entry.id === "string" ? entry.id : ""
      })
      .filter((name) => name.length > 0)
      .slice(0, 8)
  }, [overview])

  const loadOverview = async () => {
    setIsLoading(true)
    setError(null)

    try {
      const result = await getGraphOverview()
      setOverview(result)
      setGraph(result.graph)
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load graph overview")
    } finally {
      setIsLoading(false)
    }
  }

  useEffect(() => {
    void loadOverview()
  }, [])

  const flowNodes = useMemo<Node<GraphNodeData>[]>(() => {
    if (!graph) {
      return []
    }

    const nodes = graph.nodes ?? []

    return nodes.map((node, index) => ({
      id: node.id,
      position: createFallbackPosition(index),
      data: {
        label: node.label,
        entityType: node.entity_type,
        docCount: node.doc_count,
      },
      style: {
        borderRadius: 14,
        border: "1px solid var(--border)",
        background: "color-mix(in oklab, var(--card), #dff7ec 20%)",
        padding: 10,
        minWidth: 150,
      },
    }))
  }, [graph])

  const flowEdges = useMemo<Edge[]>(() => {
    if (!graph) {
      return []
    }

    const edges = graph.edges ?? []

    return edges.map((edge) => ({
      id: edge.id,
      source: edge.source,
      target: edge.target,
      label: edge.label,
      animated: false,
      style: {
        strokeWidth: 1.5,
      },
      labelStyle: {
        fontSize: 11,
      },
    }))
  }, [graph])

  const handleExplore = async (entity: string) => {
    const trimmed = entity.trim()
    if (!trimmed) {
      setError("Enter an entity name to expand")
      return
    }

    setIsLoading(true)
    setError(null)

    try {
      const result = await exploreGraphByEntity(trimmed, Number(hopDepth), 120)
      setGraph(result.graph)
      setQueryResultSummary(
        `Explored ${trimmed} (${result.graph.total_nodes} nodes, ${result.graph.total_edges} edges)`
      )
    } catch (err) {
      setError(err instanceof Error ? err.message : "Graph exploration failed")
    } finally {
      setIsLoading(false)
    }
  }

  const handleGraphQuery = async () => {
    if (!entityQuery.trim()) {
      setError("Enter a graph question or entity to explore")
      return
    }

    setError(null)
    setIsLoading(true)

    try {
      const result = await graphQuery({
        query: entityQuery.trim(),
        max_hops: Number(hopDepth),
        limit: 80,
        return_viz: true,
        answer_query: true,
        include_reasoning: false,
      })

      if (result.viz_graph) {
        setGraph(result.viz_graph)
      }

      setQueryResultSummary(
        result.answer
          ? result.answer
          : `Intent: ${result.nl_result.intent} · confidence ${(result.nl_result.confidence * 100).toFixed(0)}%`
      )
    } catch (err) {
      setError(err instanceof Error ? err.message : "Graph query failed")
    } finally {
      setIsLoading(false)
    }
  }

  return (
    <div className="grid gap-4 lg:grid-cols-[340px_1fr]">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Network className="size-5" /> Knowledge Graph Explorer
          </CardTitle>
          <CardDescription>
            Inspect entities and relationships using overview, entity expansion, or NL graph query.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="space-y-2">
            <p className="text-sm font-medium">Hop depth</p>
            <Select value={hopDepth} onValueChange={(value) => setHopDepth(value ?? "1")}>
              <SelectTrigger className="w-full">
                <SelectValue placeholder="Hop depth" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="1">1 hop</SelectItem>
                <SelectItem value="2">2 hops</SelectItem>
                <SelectItem value="3">3 hops</SelectItem>
              </SelectContent>
            </Select>
          </div>

          <div className="space-y-2">
            <p className="text-sm font-medium">Explore entity</p>
            <Input
              placeholder="OpenAI"
              value={entityQuery}
              onChange={(event) => setEntityQuery(event.target.value)}
            />
            <div className="grid grid-cols-2 gap-2">
              <Button
                variant="outline"
                disabled={entityQuery.trim().length === 0}
                onClick={() => void handleExplore(entityQuery.trim())}
              >
                Expand
              </Button>
              <Button onClick={() => void handleGraphQuery()}>
                <Search className="size-4" /> Query
              </Button>
            </div>

            {suggestedEntities.length > 0 ? (
              <div className="flex flex-wrap gap-2 pt-1">
                {suggestedEntities.map((entity) => (
                  <Button
                    key={entity}
                    size="xs"
                    variant="secondary"
                    onClick={() => {
                      setEntityQuery(entity)
                      void handleExplore(entity)
                    }}
                  >
                    {entity}
                  </Button>
                ))}
              </div>
            ) : null}
          </div>

          <Button variant="outline" className="w-full" onClick={() => void loadOverview()}>
            Reset to overview
          </Button>

          <div className="rounded-xl border bg-muted/20 p-3 text-sm">
            <p className="mb-2 font-medium">Graph Stats</p>
            <div className="grid grid-cols-2 gap-2 text-xs text-muted-foreground">
              <span>Entities: {Number(stats.entity_count ?? 0)}</span>
              <span>Docs: {Number(stats.doc_count ?? 0)}</span>
              <span>Relations: {Number(stats.relation_count ?? 0)}</span>
              <span>Types: {Object.keys(overview?.entity_types ?? {}).length}</span>
            </div>
          </div>

          {queryResultSummary ? (
            <div className="rounded-xl border bg-card/80 p-3 text-sm leading-6">
              {queryResultSummary}
            </div>
          ) : null}

          {error ? <p className="text-sm text-destructive">{error}</p> : null}
        </CardContent>
      </Card>

      <Card className="min-h-[620px]">
        <CardHeader className="pb-2">
          <div className="flex items-center justify-between gap-2">
            <CardTitle>Interactive Graph</CardTitle>
            <div className="flex items-center gap-2">
              <Badge variant="outline">{graph?.total_nodes ?? 0} nodes</Badge>
              <Badge variant="outline">{graph?.total_edges ?? 0} edges</Badge>
            </div>
          </div>
          <CardDescription>
            Click a node to expand around it using the selected hop depth.
          </CardDescription>
        </CardHeader>
        <CardContent className="h-[540px]">
          {isLoading ? (
            <div className="flex h-full items-center justify-center text-sm text-muted-foreground">
              <LoaderCircle className="mr-2 size-4 animate-spin" /> Loading graph...
            </div>
          ) : null}

          {!isLoading && flowNodes.length === 0 ? (
            <div className="flex h-full items-center justify-center text-sm text-muted-foreground">
              Graph is empty for the current query.
            </div>
          ) : null}

          {!isLoading && flowNodes.length > 0 ? (
            <ReactFlow
              nodes={flowNodes}
              edges={flowEdges}
              fitView
              onNodeClick={(_, node) => {
                void handleExplore(node.id)
              }}
            >
              <Background gap={20} size={1} />
              <Controls />
              <MiniMap pannable zoomable />
            </ReactFlow>
          ) : null}
        </CardContent>
      </Card>
    </div>
  )
}
