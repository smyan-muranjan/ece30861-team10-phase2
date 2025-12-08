import axios, { AxiosError } from 'axios'
import client from './client'

export interface ArtifactMetadata {
  name: string
  id: number
  type: 'model' | 'dataset' | 'code'
}

export interface ArtifactData {
  url: string
  download_url?: string
  JSProgram?: string
}

export interface Artifact {
  metadata: ArtifactMetadata
  data: ArtifactData
}

// Custom error types for better error handling
export class APIError extends Error {
  constructor(
    message: string,
    public statusCode?: number,
    public response?: any
  ) {
    super(message)
    this.name = 'APIError'
  }
}

export class TimeoutError extends Error {
  constructor(message: string = 'Request timed out. The Lambda function may have exceeded its timeout limit.') {
    super(message)
    this.name = 'TimeoutError'
  }
}

export class NetworkError extends Error {
  constructor(message: string = 'Network error. Please check your connection.') {
    super(message)
    this.name = 'NetworkError'
  }
}

// Helper function to handle errors
function handleError(error: unknown): never {
  if (axios.isAxiosError(error)) {
    const axiosError = error as AxiosError
    
    // Timeout detection
    if (axiosError.code === 'ECONNABORTED' || axiosError.message.includes('timeout')) {
      throw new TimeoutError()
    }
    
    // Network errors
    if (axiosError.code === 'ERR_NETWORK' || axiosError.code === 'ECONNREFUSED') {
      throw new NetworkError()
    }
    
    // API errors with response
    if (axiosError.response) {
      const statusCode = axiosError.response.status
      const detail = (axiosError.response.data as any)?.detail || axiosError.message
      throw new APIError(detail || `API error: ${statusCode}`, statusCode, axiosError.response.data)
    }
  }
  
  // Unknown error
  throw new Error(error instanceof Error ? error.message : 'Unknown error occurred')
}

export interface ArtifactQuery {
  name: string
  types?: ('model' | 'dataset' | 'code')[]
}

export interface ModelRating {
  name: string
  category: string
  net_score: number
  net_score_latency: number
  ramp_up_time: number
  ramp_up_time_latency: number
  bus_factor: number
  bus_factor_latency: number
  performance_claims: number
  performance_claims_latency: number
  license: number
  license_latency: number
  dataset_and_code_score: number
  dataset_and_code_score_latency: number
  dataset_quality: number
  dataset_quality_latency: number
  code_quality: number
  code_quality_latency: number
  reproducibility: number
  reproducibility_latency: number
  reviewedness: number
  reviewedness_latency: number
  tree_score: number
  tree_score_latency: number
  size_score: Record<string, number>
  size_score_latency: number
}

export interface ArtifactLineageNode {
  artifact_id: number
  name: string
  source: string
}

export interface ArtifactLineageEdge {
  from_node_artifact_id: number
  to_node_artifact_id: number
  relationship: string
}

export interface ArtifactLineageGraph {
  nodes: ArtifactLineageNode[]
  edges: ArtifactLineageEdge[]
  treescore?: number | null
}

export interface EnumerateResponse {
  artifacts: ArtifactMetadata[]
  offset?: string
}

// Create artifact
export async function createArtifact(
  artifactType: 'model' | 'dataset' | 'code',
  data: ArtifactData,
  timeout: number = 300000 // 5 minutes for large uploads
): Promise<Artifact> {
  try {
    const response = await client.post(`/artifact/${artifactType}`, data, {
      timeout,
    })
    return response.data
  } catch (error) {
    handleError(error)
  }
}

// Get artifact by ID
export async function getArtifact(
  artifactType: 'model' | 'dataset' | 'code',
  artifactId: number
): Promise<Artifact> {
  try {
    const response = await client.get(`/artifacts/${artifactType}/${artifactId}`)
    return response.data
  } catch (error) {
    handleError(error)
  }
}

// Enumerate artifacts
export async function enumerateArtifacts(
  queries: ArtifactQuery[],
  offset?: string
): Promise<EnumerateResponse> {
  try {
    const params = offset ? { offset } : {}
    const response = await client.post('/artifacts', queries, { params })
    return {
      artifacts: response.data,
      offset: response.headers.offset,
    }
  } catch (error) {
    handleError(error)
  }
}

// Rate artifact
export async function rateArtifact(
  artifactType: 'model' | 'dataset' | 'code',
  artifactId: number,
  timeout: number = 300000 // 5 minutes for rating computation
): Promise<ModelRating> {
  try {
    const response = await client.get(`/artifact/${artifactType}/${artifactId}/rate`, {
      timeout,
    })
    return response.data
  } catch (error) {
    handleError(error)
  }
}

// Get lineage graph
export async function getLineageGraph(
  artifactType: 'model' | 'dataset' | 'code',
  artifactId: number
): Promise<ArtifactLineageGraph> {
  try {
    const response = await client.get(`/artifact/${artifactType}/${artifactId}/lineage`)
    return response.data
  } catch (error) {
    handleError(error)
  }
}

// Search by regex
export async function searchByRegex(
  regex: string
): Promise<ArtifactMetadata[]> {
  try {
    const response = await client.post('/artifact/byRegEx', { regex })
    return response.data
  } catch (error) {
    handleError(error)
  }
}

// Ingest from HuggingFace
export async function ingestFromHuggingFace(
  modelId: string,
  timeout: number = 1200000 // 20 minutes for large model downloads
): Promise<any> {
  try {
    const response = await client.post('/artifact/model/ingestFromHuggingFace', {
      modelId,
    }, { timeout })
    return response.data
  } catch (error) {
    handleError(error)
  }
}

// Download artifact
export async function downloadArtifact(
  artifactType: 'model' | 'dataset' | 'code',
  artifactId: number,
  part?: 'weights' | 'datasets' | 'code',
  timeout: number = 600000 // 10 minutes for large downloads
): Promise<Blob> {
  try {
    const params = part ? { part } : {}
    const response = await client.get(`/artifact/${artifactType}/${artifactId}/download`, {
      params,
      responseType: 'blob',
      timeout,
    })
    return response.data
  } catch (error) {
    handleError(error)
  }
}

// Reset registry (admin function)
export async function resetRegistry(): Promise<void> {
  try {
    await client.delete('/reset')
  } catch (error) {
    handleError(error)
  }
}

