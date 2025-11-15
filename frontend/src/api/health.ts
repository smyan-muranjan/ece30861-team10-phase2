import client from './client'

export interface HealthMetrics {
  requests_per_second?: number
  error_rate?: number
  average_latency?: number
  median_latency?: number
  p99_latency?: number
  active_downloads?: number
  storage_usage_mb?: number
}

export interface HealthComponent {
  name: string
  status: 'healthy' | 'degraded' | 'unhealthy'
  issues?: string[]
  log_references?: string[]
}

export interface HealthComponentsResponse {
  components: HealthComponent[]
  window_minutes?: number
  timeline?: any
}

// Get basic health
export async function getHealth(): Promise<void> {
  await client.get('/health')
}

// Get component health
export async function getComponentHealth(
  windowMinutes?: number,
  includeTimeline?: boolean
): Promise<HealthComponentsResponse> {
  const params: any = {}
  if (windowMinutes) params.windowMinutes = windowMinutes
  if (includeTimeline !== undefined) params.includeTimeline = includeTimeline
  
  const response = await client.get('/health/components', { params })
  return response.data
}


