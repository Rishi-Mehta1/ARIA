const DEFAULT_API_BASE_URL = "http://127.0.0.1:8000"

let cachedBaseUrl: string | null = null

function normalizeApiBaseUrl(rawBaseUrl: string): string {
  try {
    const parsed = new URL(rawBaseUrl)
    return parsed.toString().replace(/\/$/, "")
  } catch {
    throw new Error(
      "NEXT_PUBLIC_API_BASE_URL must be a valid absolute URL, for example http://127.0.0.1:8000"
    )
  }
}

export function getApiBaseUrl(): string {
  if (cachedBaseUrl) {
    return cachedBaseUrl
  }

  const configured = process.env.NEXT_PUBLIC_API_BASE_URL?.trim()
  if (!configured) {
    if (process.env.NODE_ENV === "development") {
      throw new Error(
        "Missing NEXT_PUBLIC_API_BASE_URL in development. Add it to frontend/.env.local"
      )
    }
    cachedBaseUrl = DEFAULT_API_BASE_URL
    return cachedBaseUrl
  }

  cachedBaseUrl = normalizeApiBaseUrl(configured)
  return cachedBaseUrl
}

export function toApiUrl(path: string): string {
  const normalizedPath = path.startsWith("/") ? path : `/${path}`
  return `${getApiBaseUrl()}${normalizedPath}`
}
