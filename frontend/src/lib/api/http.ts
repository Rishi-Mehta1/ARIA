import { toApiUrl } from "@/lib/env"

type QueryParamValue = string | number | boolean | null | undefined

export type QueryParams = Record<string, QueryParamValue>

export class ApiError extends Error {
  readonly status: number
  readonly detail: unknown

  constructor(status: number, detail: unknown) {
    const message =
      typeof detail === "string"
        ? detail
        : typeof detail === "object" && detail !== null && "detail" in detail
          ? String((detail as { detail: unknown }).detail)
          : `Request failed with status ${status}`

    super(message)
    this.name = "ApiError"
    this.status = status
    this.detail = detail
  }
}

type ApiRequestOptions = Omit<RequestInit, "body"> & {
  query?: QueryParams
  body?: BodyInit | Record<string, unknown> | null
}

function withQuery(path: string, query?: QueryParams): string {
  if (!query) {
    return toApiUrl(path)
  }

  const url = new URL(toApiUrl(path))
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null || value === "") {
      continue
    }
    url.searchParams.set(key, String(value))
  }

  return url.toString()
}

async function parsePayload(response: Response): Promise<unknown> {
  const contentType = response.headers.get("content-type") ?? ""
  if (contentType.includes("application/json")) {
    return response.json()
  }
  return response.text()
}

export async function apiRequest<T>(path: string, options: ApiRequestOptions = {}): Promise<T> {
  const { query, body, headers, ...rest } = options

  const finalHeaders = new Headers(headers)
  let finalBody: BodyInit | null | undefined = null

  if (body instanceof FormData || typeof body === "string" || body instanceof URLSearchParams) {
    finalBody = body
  } else if (body) {
    finalHeaders.set("Content-Type", "application/json")
    finalBody = JSON.stringify(body)
  }

  const response = await fetch(withQuery(path, query), {
    ...rest,
    headers: finalHeaders,
    body: finalBody,
  })

  const payload = await parsePayload(response)
  if (!response.ok) {
    throw new ApiError(response.status, payload)
  }

  return payload as T
}
