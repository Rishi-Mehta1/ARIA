param(
    [string]$BaseUrl = "http://127.0.0.1:8000",
    [string]$UploadFilePath = "",
    [int]$PollSeconds = 2,
    [int]$TimeoutSeconds = 240,
    [string]$EntityName = "Rishi Mehta"
)

$ErrorActionPreference = "Stop"

function Write-Step {
    param([string]$Message)
    Write-Host "[ARIA-E2E] $Message" -ForegroundColor Cyan
}

function Convert-ToJsonBody {
    param([object]$Object)
    return ($Object | ConvertTo-Json -Depth 10)
}

$cleanupTempFile = $false
if ([string]::IsNullOrWhiteSpace($UploadFilePath)) {
    $tmpDir = Join-Path $PSScriptRoot "..\..\storage\tmp"
    New-Item -ItemType Directory -Path $tmpDir -Force | Out-Null
    $UploadFilePath = Join-Path $tmpDir "phase7-e2e-upload.txt"

    @"
ARIA E2E sample document.
This text validates upload, processing, and RAG query flow.
PostgreSQL failover should be coordinated with cutover checkpoints.
"@ | Set-Content -Path $UploadFilePath -Encoding UTF8

    $cleanupTempFile = $true
}

if (-not (Test-Path $UploadFilePath)) {
    throw "Upload file not found: $UploadFilePath"
}

try {
    Write-Step "Uploading document: $UploadFilePath"
    $uploadResponse = Invoke-RestMethod -Method Post -Uri "$BaseUrl/api/v1/ingest/upload" -Form @{
        file = Get-Item -LiteralPath $UploadFilePath
        metadata = '{"source":"ps-e2e","phase":"7.3"}'
    }

    $docId = $uploadResponse.doc_id
    if ([string]::IsNullOrWhiteSpace($docId)) {
        throw "Upload succeeded but doc_id was missing."
    }

    Write-Step "Uploaded doc_id: $docId"

    Write-Step "Starting ingestion pipeline"
    $null = Invoke-RestMethod -Method Post -Uri "$BaseUrl/api/v1/ingest/process/$docId"

    Write-Step "Polling ingestion status until completed"
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    $statusResponse = $null
    while ((Get-Date) -lt $deadline) {
        $statusResponse = Invoke-RestMethod -Method Get -Uri "$BaseUrl/api/v1/ingest/status/$docId"

        if ($statusResponse.status -eq "completed") {
            break
        }

        if ($statusResponse.status -eq "failed") {
            $errorText = if ($statusResponse.error) { $statusResponse.error } else { "unknown error" }
            throw "Ingestion failed for doc_id=$docId. Error: $errorText"
        }

        Start-Sleep -Seconds $PollSeconds
    }

    if ($null -eq $statusResponse -or $statusResponse.status -ne "completed") {
        throw "Ingestion timed out before completion for doc_id=$docId."
    }

    Write-Step "Ingestion completed with total_chunks=$($statusResponse.total_chunks)"

    Write-Step "Running deterministic chat call (/api/v1/chat/agent)"
    $chatBody = Convert-ToJsonBody @{
        query = "Summarize this uploaded document with key risk points."
        session_id = $null
        max_iterations = 10
        doc_filters = @{
            doc_ids = @($docId)
            doc_types = $null
            filename = $null
        }
        tools_override = $null
    }

    $chatResponse = Invoke-RestMethod -Method Post -Uri "$BaseUrl/api/v1/chat/agent" -ContentType "application/json" -Body $chatBody
    if ([string]::IsNullOrWhiteSpace($chatResponse.answer)) {
        throw "Chat response did not return an answer."
    }

    Write-Step "Chat answer received (tool_calls_made=$($chatResponse.tool_calls_made), iterations=$($chatResponse.iterations))"

    Write-Step "Executing graph explore call (/api/v1/graph/explore)"
    $graphBody = Convert-ToJsonBody @{
        entity_name = $EntityName
        hop_depth = 1
        relation_types = $null
        entity_types = $null
        limit = 100
        layout_hint = "force"
    }

    $graphResponse = Invoke-RestMethod -Method Post -Uri "$BaseUrl/api/v1/graph/explore" -ContentType "application/json" -Body $graphBody
    if ($null -eq $graphResponse.graph) {
        throw "Graph explore response did not include graph payload."
    }

    Write-Step "Graph explore succeeded (nodes=$($graphResponse.graph.total_nodes), edges=$($graphResponse.graph.total_edges))"

    Write-Host "" 
    Write-Host "Phase 7.3 E2E flow completed successfully." -ForegroundColor Green
    Write-Host "doc_id: $docId"
    Write-Host "answer_preview: $($chatResponse.answer.Substring(0, [Math]::Min(140, $chatResponse.answer.Length)))"
    Write-Host "graph_nodes: $($graphResponse.graph.total_nodes)"
}
finally {
    if ($cleanupTempFile -and (Test-Path $UploadFilePath)) {
        Remove-Item -LiteralPath $UploadFilePath -Force -ErrorAction SilentlyContinue
    }
}
