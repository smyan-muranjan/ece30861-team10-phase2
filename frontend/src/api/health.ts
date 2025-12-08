import axios, { AxiosError } from 'axios'
import client from './client'

// Error types (shared with artifacts.ts)
class APIError extends Error {
  constructor(
    message: string,
    public statusCode?: number,
    public response?: any
  ) {
    super(message)
    this.name = 'APIError'
  }
}

class TimeoutError extends Error {
  constructor(message: string = 'Request timed out. The Lambda function may have exceeded its timeout limit.') {
    super(message)
    this.name = 'TimeoutError'
  }
}

class NetworkError extends Error {
  constructor(message: string = 'Network error. Please check your connection.') {
    super(message)
    this.name = 'NetworkError'
  }
}

export type HealthStatus = 'ok' | 'degraded' | 'critical' | 'unknown'

export interface HealthRequestSummary {
  window_start: string
  window_end: string
  total_requests?: number
  per_route?: Record<string, number>
  per_artifact_type?: Record<string, number>
  unique_clients?: number
}

export interface HealthComponentBrief {
  id: string
  display_name?: string
  status: HealthStatus
  issue_count?: number
  last_event_at?: string
}

export interface HealthLogReference {
  label: string
  url: string
  tail_available?: boolean
  last_updated_at?: string
}

export interface HealthTimelineEntry {
  bucket: string
  value: number
  unit?: string
}

export interface HealthIssue {
  code: string
  severity: 'info' | 'warning' | 'error'
  summary: string
  details?: string
}

export interface HealthMetricValue {
  [key: string]: number | string | boolean
}

export interface HealthComponentDetail {
  id: string
  display_name?: string
  status: HealthStatus
  observed_at: string
  description?: string
  metrics?: HealthMetricValue
  issues?: HealthIssue[]
  timeline?: HealthTimelineEntry[]
  logs?: HealthLogReference[]
}

export interface HealthComponentCollection {
  components: HealthComponentDetail[]
  generated_at: string
  window_minutes?: number
}

// Legacy interface for backward compatibility
export interface HealthComponent {
  name: string
  status: 'healthy' | 'degraded' | 'unhealthy'
  issues?: string[]
  log_references?: string[]
  metrics?: Record<string, number | string>
}

export interface HealthComponentsResponse {
  components: HealthComponent[]
  window_minutes?: number
  timeline?: any
}

// Helper function to handle errors
function handleError(error: unknown): never {
  if (axios.isAxiosError(error)) {
    const axiosError = error as AxiosError
    
    if (axiosError.code === 'ECONNABORTED' || axiosError.message.includes('timeout')) {
      throw new TimeoutError()
    }
    
    if (axiosError.code === 'ERR_NETWORK' || axiosError.code === 'ECONNREFUSED') {
      throw new NetworkError()
    }
    
    if (axiosError.response) {
      const statusCode = axiosError.response.status
      const detail = (axiosError.response.data as any)?.detail || axiosError.message
      throw new APIError(detail || `API error: ${statusCode}`, statusCode, axiosError.response.data)
    }
  }
  
  throw new Error(error instanceof Error ? error.message : 'Unknown error occurred')
}

// Get basic health (heartbeat check)
export async function getHealth(): Promise<void> {
  try {
    await client.get('/health', { timeout: 10000 })
  } catch (error) {
    handleError(error)
  }
}

// Get component health (detailed CloudWatch metrics)
export async function getComponentHealth(
  windowMinutes?: number,
  includeTimeline?: boolean
): Promise<HealthComponentCollection> {
  try {
    const params: any = {}
    if (windowMinutes !== undefined) {
      params.windowMinutes = Math.max(5, Math.min(1440, windowMinutes)) // Clamp between 5-1440
    }
    if (includeTimeline !== undefined) {
      params.includeTimeline = includeTimeline
    }
    
    const response = await client.get('/health/components', { 
      params,
      timeout: 30000 // 30 seconds for CloudWatch queries
    })
    return response.data
  } catch (error) {
    handleError(error)
  }
}

// Legacy function for backward compatibility
export async function getComponentHealthLegacy(
  windowMinutes?: number,
  includeTimeline?: boolean
): Promise<HealthComponentsResponse> {
  try {
    const collection = await getComponentHealth(windowMinutes, includeTimeline)
    // Transform to legacy format
    return {
      components: collection.components.map(comp => {
        // Map OpenAPI status values to legacy format
        let status: 'healthy' | 'degraded' | 'unhealthy'
        if (comp.status === 'ok') {
          status = 'healthy'
        } else if (comp.status === 'critical') {
          status = 'unhealthy'
        } else {
          // 'degraded' or 'unknown' -> 'degraded'
          status = 'degraded'
        }
        
        // Filter metrics to only include string/number values (exclude booleans)
        const filteredMetrics: Record<string, string | number> = {}
        if (comp.metrics) {
          Object.entries(comp.metrics).forEach(([key, value]) => {
            if (typeof value === 'string' || typeof value === 'number') {
              filteredMetrics[key] = value
            }
          })
        }
        
        return {
          name: comp.display_name || comp.id,
          status,
          issues: comp.issues?.map(issue => `${issue.severity}: ${issue.summary}`) || [],
          log_references: comp.logs?.map(log => log.url) || [],
          metrics: filteredMetrics
        }
      }),
      window_minutes: collection.window_minutes,
      timeline: collection.components.flatMap(comp => comp.timeline || [])
    }
  } catch (error) {
    handleError(error)
  }
}


