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
}

export interface EnumerateResponse {
  artifacts: ArtifactMetadata[]
  offset?: string
}

// Create artifact
export async function createArtifact(
  artifactType: 'model' | 'dataset' | 'code',
  data: ArtifactData
): Promise<Artifact> {
  const response = await client.post(`/artifact/${artifactType}`, data)
  return response.data
}

// Get artifact by ID
export async function getArtifact(
  artifactType: 'model' | 'dataset' | 'code',
  artifactId: number
): Promise<Artifact> {
  const response = await client.get(`/artifact/${artifactType}/${artifactId}`)
  return response.data
}

// Enumerate artifacts
export async function enumerateArtifacts(
  queries: ArtifactQuery[],
  offset?: string
): Promise<EnumerateResponse> {
  const params = offset ? { offset } : {}
  const response = await client.post('/artifacts', queries, { params })
  return {
    artifacts: response.data,
    offset: response.headers.offset,
  }
}

// Rate artifact
export async function rateArtifact(
  artifactType: 'model' | 'dataset' | 'code',
  artifactId: number
): Promise<ModelRating> {
  const response = await client.get(`/artifact/${artifactType}/${artifactId}/rate`)
  return response.data
}

// Get lineage graph (currently only supported for models)
export async function getLineageGraph(
  artifactType: 'model' | 'dataset' | 'code',
  artifactId: number
): Promise<ArtifactLineageGraph> {
  // Lineage is currently only supported for models per the API spec
  if (artifactType !== 'model') {
    throw new Error('Lineage is only supported for models')
  }
  const response = await client.get(`/artifact/model/${artifactId}/lineage`)
  return response.data
}

// Search by regex
export async function searchByRegex(
  regex: string
): Promise<ArtifactMetadata[]> {
  const response = await client.post('/artifact/byRegEx', { regex })
  return response.data
}

// Ingest from HuggingFace
export async function ingestFromHuggingFace(modelId: string): Promise<any> {
  const response = await client.post('/artifact/model/ingestFromHuggingFace', {
    modelId,
  })
  return response.data
}

// Download artifact
export async function downloadArtifact(
  artifactType: 'model' | 'dataset' | 'code',
  artifactId: number,
  part?: 'weights' | 'datasets' | 'code'
): Promise<Blob> {
  const params = part ? { part } : {}
  const response = await client.get(`/artifact/${artifactType}/${artifactId}/download`, {
    params,
    responseType: 'blob',
  })
  return response.data
}

