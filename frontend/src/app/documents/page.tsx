"use client"

import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import { FileUp, LinkIcon, LoaderCircle, RefreshCcw, Trash2 } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Progress } from "@/components/ui/progress"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import {
  deleteDocument,
  getDocumentStatus,
  getIngestionSummary,
  listDocuments,
  processDocument,
  uploadDocument,
  uploadUrl,
} from "@/lib/api/ingest"
import type { DocumentStatusResponse, IngestionSummary, UploadResponse } from "@/lib/api/types"

type DragState = "idle" | "active"

type UploadTracker = {
  docId: string
  filename: string
  status: string
  progress: number
  error?: string | null
}

type StatusFilter = "all" | "pending" | "processing" | "completed" | "failed"
type DocTypeFilter = "all" | "pdf" | "docx" | "txt" | "url"

const statusColorMap: Record<string, "secondary" | "default" | "destructive"> = {
  pending: "secondary",
  processing: "default",
  completed: "default",
  failed: "destructive",
}

function statusToProgress(status: string, hasPipelineData: boolean): number {
  if (status === "pending") {
    return 20
  }
  if (status === "processing") {
    return hasPipelineData ? 80 : 55
  }
  return 100
}

function niceDate(value: string): string {
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) {
    return "-"
  }

  return parsed.toLocaleString()
}

export default function DocumentsPage() {
  const [documents, setDocuments] = useState<DocumentStatusResponse[]>([])
  const [summary, setSummary] = useState<IngestionSummary | null>(null)
  const [page, setPage] = useState(1)
  const [totalPages, setTotalPages] = useState(1)
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all")
  const [docTypeFilter, setDocTypeFilter] = useState<DocTypeFilter>("all")
  const [dragState, setDragState] = useState<DragState>("idle")
  const [urlInput, setUrlInput] = useState("")
  const [isUploading, setIsUploading] = useState(false)
  const [processingDocId, setProcessingDocId] = useState<string | null>(null)
  const [tracker, setTracker] = useState<UploadTracker | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [isLoading, setIsLoading] = useState(false)

  const fileInputRef = useRef<HTMLInputElement | null>(null)

  const refreshDocuments = useCallback(async () => {
    setIsLoading(true)
    setError(null)

    try {
      const [docsResult, summaryResult] = await Promise.all([
        listDocuments({
          page,
          pageSize: 10,
          status: statusFilter === "all" ? "" : statusFilter,
          docType: docTypeFilter === "all" ? "" : docTypeFilter,
        }),
        getIngestionSummary(),
      ])

      setDocuments(docsResult.documents)
      setTotalPages(Math.max(1, docsResult.total_pages))
      setSummary(summaryResult)
    } catch (err) {
      const message = err instanceof Error ? err.message : "Failed to load documents"
      setError(message)
    } finally {
      setIsLoading(false)
    }
  }, [docTypeFilter, page, statusFilter])

  useEffect(() => {
    void refreshDocuments()
  }, [refreshDocuments])

  useEffect(() => {
    setPage(1)
  }, [statusFilter, docTypeFilter])

  useEffect(() => {
    if (!tracker || (tracker.status !== "pending" && tracker.status !== "processing")) {
      return
    }

    const poll = async () => {
      try {
        const status = await getDocumentStatus(tracker.docId)
        setTracker({
          docId: status.doc_id,
          filename: status.filename,
          status: status.status,
          error: status.error,
          progress: statusToProgress(status.status, status.total_chunks !== null),
        })

        if (status.status === "completed" || status.status === "failed") {
          await refreshDocuments()
        }
      } catch (err) {
        setTracker((current) => {
          if (!current) {
            return null
          }

          return {
            ...current,
            status: "failed",
            error: err instanceof Error ? err.message : "Failed to fetch ingestion status",
            progress: 100,
          }
        })
      }
    }

    void poll()
    const interval = window.setInterval(() => {
      void poll()
    }, 1500)

    return () => {
      window.clearInterval(interval)
    }
  }, [refreshDocuments, tracker])

  const summaryCards = useMemo(
    () => [
      { label: "Documents", value: summary?.total_documents ?? 0 },
      { label: "Vectors", value: summary?.total_vectors ?? 0 },
      { label: "Entities", value: summary?.total_entities ?? 0 },
      { label: "Relations", value: summary?.total_relations ?? 0 },
    ],
    [summary]
  )

  const beginProcessing = async (record: UploadResponse) => {
    await processDocument(record.doc_id)
    setTracker({
      docId: record.doc_id,
      filename: record.filename,
      status: "processing",
      progress: 45,
    })
  }

  const handleFileUpload = async (file: File) => {
    setIsUploading(true)
    setError(null)

    try {
      const uploaded = await uploadDocument(file, { source: "frontend-wrapper" })
      await beginProcessing(uploaded)
      await refreshDocuments()
    } catch (err) {
      setError(err instanceof Error ? err.message : "File upload failed")
    } finally {
      setIsUploading(false)
    }
  }

  const handleUrlUpload = async () => {
    if (!urlInput.trim()) {
      setError("Enter a URL to ingest")
      return
    }

    setIsUploading(true)
    setError(null)

    try {
      const uploaded = await uploadUrl({
        url: urlInput.trim(),
        metadata: { source: "url" },
      })
      await beginProcessing(uploaded)
      setUrlInput("")
      await refreshDocuments()
    } catch (err) {
      setError(err instanceof Error ? err.message : "URL ingestion failed")
    } finally {
      setIsUploading(false)
    }
  }

  const handleDrop = async (event: React.DragEvent<HTMLDivElement>) => {
    event.preventDefault()
    setDragState("idle")

    const file = event.dataTransfer.files?.[0]
    if (!file) {
      return
    }

    await handleFileUpload(file)
  }

  const handleDelete = async (docId: string) => {
    setError(null)

    try {
      await deleteDocument(docId)
      setTracker((current) => (current?.docId === docId ? null : current))
      await refreshDocuments()
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed")
    }
  }

  const handleReprocess = async (document: DocumentStatusResponse) => {
    setError(null)
    setProcessingDocId(document.doc_id)

    try {
      await processDocument(document.doc_id)
      setTracker({
        docId: document.doc_id,
        filename: document.filename,
        status: "processing",
        progress: 45,
      })
      await refreshDocuments()
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start processing")
    } finally {
      setProcessingDocId(null)
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-3xl font-semibold tracking-tight">Document Ingestion</h1>
          <p className="text-muted-foreground">
            Upload files or URLs, track processing, and manage your indexed library.
          </p>
        </div>
        <Button
          variant="outline"
          onClick={() => {
            void refreshDocuments()
          }}
        >
          <RefreshCcw className="size-4" /> Refresh
        </Button>
      </div>

      <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {summaryCards.map((item) => (
          <Card key={item.label} className="bg-card/90">
            <CardHeader className="pb-2">
              <CardDescription>{item.label}</CardDescription>
              <CardTitle className="text-2xl">{item.value.toLocaleString()}</CardTitle>
            </CardHeader>
          </Card>
        ))}
      </section>

      <section className="grid gap-4 lg:grid-cols-[1.15fr_0.85fr]">
        <Card>
          <CardHeader>
            <CardTitle>Upload Files</CardTitle>
            <CardDescription>Drop PDF, DOCX, or TXT files and ARIA will process them in the background.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div
              onDragEnter={(event) => {
                event.preventDefault()
                setDragState("active")
              }}
              onDragOver={(event) => {
                event.preventDefault()
                setDragState("active")
              }}
              onDragLeave={(event) => {
                event.preventDefault()
                setDragState("idle")
              }}
              onDrop={(event) => {
                void handleDrop(event)
              }}
              className={`rounded-2xl border border-dashed p-8 text-center transition-colors ${
                dragState === "active" ? "border-primary bg-primary/5" : "border-border bg-muted/30"
              }`}
            >
              <FileUp className="mx-auto mb-3 size-7 text-primary" />
              <p className="font-medium">Drag and drop documents here</p>
              <p className="text-sm text-muted-foreground">or click to choose a file</p>
              <input
                ref={fileInputRef}
                type="file"
                className="hidden"
                accept=".pdf,.docx,.txt"
                onChange={(event) => {
                  const file = event.target.files?.[0]
                  if (file) {
                    void handleFileUpload(file)
                  }
                  event.target.value = ""
                }}
              />
              <Button
                className="mt-4"
                onClick={() => fileInputRef.current?.click()}
                disabled={isUploading}
              >
                {isUploading ? <LoaderCircle className="size-4 animate-spin" /> : null}
                Choose File
              </Button>
            </div>

            <div className="space-y-2 rounded-xl border bg-muted/20 p-4">
              <p className="text-sm font-medium">Or ingest from URL</p>
              <div className="flex flex-wrap gap-2">
                <Input
                  value={urlInput}
                  placeholder="https://example.com/report"
                  onChange={(event) => setUrlInput(event.target.value)}
                />
                <Button onClick={handleUrlUpload} disabled={isUploading}>
                  <LinkIcon className="size-4" /> Add URL
                </Button>
              </div>
            </div>

            {tracker ? (
              <div className="space-y-2 rounded-xl border bg-card/80 p-4">
                <div className="flex items-center justify-between gap-3">
                  <p className="font-medium">{tracker.filename}</p>
                  <Badge variant={statusColorMap[tracker.status] ?? "secondary"}>{tracker.status}</Badge>
                </div>
                <Progress value={tracker.progress} />
                {tracker.error ? <p className="text-sm text-destructive">{tracker.error}</p> : null}
              </div>
            ) : null}

            {error ? <p className="text-sm text-destructive">{error}</p> : null}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Filters</CardTitle>
            <CardDescription>Slice the library by status and document type.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <Select
              value={statusFilter}
              onValueChange={(value) => setStatusFilter((value as StatusFilter | null) ?? "all")}
            >
              <SelectTrigger className="w-full">
                <SelectValue placeholder="Status" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All statuses</SelectItem>
                <SelectItem value="pending">Pending</SelectItem>
                <SelectItem value="processing">Processing</SelectItem>
                <SelectItem value="completed">Completed</SelectItem>
                <SelectItem value="failed">Failed</SelectItem>
              </SelectContent>
            </Select>

            <Select
              value={docTypeFilter}
              onValueChange={(value) => setDocTypeFilter((value as DocTypeFilter | null) ?? "all")}
            >
              <SelectTrigger className="w-full">
                <SelectValue placeholder="Document type" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All types</SelectItem>
                <SelectItem value="pdf">PDF</SelectItem>
                <SelectItem value="docx">DOCX</SelectItem>
                <SelectItem value="txt">TXT</SelectItem>
                <SelectItem value="url">URL</SelectItem>
              </SelectContent>
            </Select>

            <Button
              className="w-full"
              variant="outline"
              onClick={() => {
                setStatusFilter("all")
                setDocTypeFilter("all")
                setPage(1)
              }}
            >
              Reset Filters
            </Button>
          </CardContent>
        </Card>
      </section>

      <section className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-xl font-semibold">Document Library</h2>
          <p className="text-sm text-muted-foreground">
            Page {page} of {totalPages}
          </p>
        </div>

        <div className="space-y-2">
          {isLoading ? (
            <Card>
              <CardContent className="flex items-center gap-2 py-6 text-sm text-muted-foreground">
                <LoaderCircle className="size-4 animate-spin" /> Loading documents...
              </CardContent>
            </Card>
          ) : null}

          {!isLoading && documents.length === 0 ? (
            <Card>
              <CardContent className="py-6 text-sm text-muted-foreground">
                No documents found for the selected filters.
              </CardContent>
            </Card>
          ) : null}

          {documents.map((document) => (
            <Card key={document.doc_id}>
              <CardContent className="flex flex-wrap items-center justify-between gap-4 py-4">
                <div className="space-y-1">
                  <p className="font-medium">{document.filename}</p>
                  <p className="text-xs text-muted-foreground">ID: {document.doc_id}</p>
                  <p className="text-xs text-muted-foreground">Updated: {niceDate(document.updated_at)}</p>
                </div>

                <div className="flex items-center gap-2">
                  <Badge variant={statusColorMap[document.status] ?? "secondary"}>{document.status}</Badge>
                  <Badge variant="outline">{document.doc_type}</Badge>
                  {document.status === "pending" || document.status === "failed" ? (
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={processingDocId === document.doc_id}
                      onClick={() => {
                        void handleReprocess(document)
                      }}
                    >
                      {processingDocId === document.doc_id ? (
                        <LoaderCircle className="size-4 animate-spin" />
                      ) : null}
                      Process
                    </Button>
                  ) : null}
                  <Button variant="outline" size="sm" onClick={() => void handleDelete(document.doc_id)}>
                    <Trash2 className="size-4" /> Delete
                  </Button>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>

        <div className="flex items-center justify-end gap-2">
          <Button
            variant="outline"
            disabled={page <= 1}
            onClick={() => setPage((current) => Math.max(1, current - 1))}
          >
            Previous
          </Button>
          <Button
            variant="outline"
            disabled={page >= totalPages}
            onClick={() => setPage((current) => Math.min(totalPages, current + 1))}
          >
            Next
          </Button>
        </div>
      </section>
    </div>
  )
}
