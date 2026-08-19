import { apiRequest } from "@/lib/api/http"
import type {
  DocumentListResponse,
  DocumentStatus,
  DocumentStatusResponse,
  DocumentType,
  IngestionSummary,
  PipelineResult,
  UploadResponse,
  URLIngestRequest,
} from "@/lib/api/types"

export type ListDocumentsParams = {
  page?: number
  pageSize?: number
  status?: DocumentStatus | ""
  docType?: DocumentType | ""
}

export async function uploadDocument(file: File, metadata?: Record<string, unknown>): Promise<UploadResponse> {
  const form = new FormData()
  form.append("file", file)
  if (metadata && Object.keys(metadata).length > 0) {
    form.append("metadata", JSON.stringify(metadata))
  }

  return apiRequest<UploadResponse>("/api/v1/ingest/upload", {
    method: "POST",
    body: form,
  })
}

export async function uploadUrl(payload: URLIngestRequest): Promise<UploadResponse> {
  return apiRequest<UploadResponse>("/api/v1/ingest/upload-url", {
    method: "POST",
    body: payload,
  })
}

export async function processDocument(docId: string): Promise<PipelineResult> {
  return apiRequest<PipelineResult>(`/api/v1/ingest/process/${docId}`, {
    method: "POST",
  })
}

export async function getDocumentStatus(docId: string): Promise<DocumentStatusResponse> {
  return apiRequest<DocumentStatusResponse>(`/api/v1/ingest/status/${docId}`)
}

export async function listDocuments(params: ListDocumentsParams = {}): Promise<DocumentListResponse> {
  return apiRequest<DocumentListResponse>("/api/v1/ingest/", {
    query: {
      page: params.page ?? 1,
      page_size: params.pageSize ?? 10,
      status: params.status,
      doc_type: params.docType,
    },
  })
}

export async function getIngestionSummary(): Promise<IngestionSummary> {
  return apiRequest<IngestionSummary>("/api/v1/ingest/summary")
}

export async function deleteDocument(docId: string): Promise<{ doc_id: string; message: string }> {
  return apiRequest<{ doc_id: string; message: string }>(`/api/v1/ingest/${docId}`, {
    method: "DELETE",
  })
}
