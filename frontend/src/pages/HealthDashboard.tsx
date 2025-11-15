import { useEffect, useState } from 'react'
import Card from '../components/Card'
import Button from '../components/Button'
import { getComponentHealth, HealthComponent } from '../api/health'
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer } from 'recharts'
import './HealthDashboard.css'

export default function HealthDashboard() {
  const [components, setComponents] = useState<HealthComponent[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [windowMinutes, setWindowMinutes] = useState(60)
  const [includeTimeline, setIncludeTimeline] = useState(false)

  useEffect(() => {
    loadHealthData()
    // Refresh every 30 seconds
    const interval = setInterval(loadHealthData, 30000)
    return () => clearInterval(interval)
  }, [windowMinutes, includeTimeline])

  const loadHealthData = async () => {
    try {
      setIsLoading(true)
      setError(null)
      const response = await getComponentHealth(windowMinutes, includeTimeline)
      setComponents(response.components || [])
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to load health data')
    } finally {
      setIsLoading(false)
    }
  }

  const getStatusColor = (status: string) => {
    switch (status) {
      case 'healthy':
        return 'var(--color-success)'
      case 'degraded':
        return 'var(--color-warning)'
      case 'unhealthy':
        return 'var(--color-error)'
      default:
        return 'var(--color-text-muted)'
    }
  }

  const getStatusIcon = (status: string) => {
    switch (status) {
      case 'healthy':
        return '✓'
      case 'degraded':
        return '⚠'
      case 'unhealthy':
        return '✗'
      default:
        return '?'
    }
  }

  // Mock data for charts - replace with real data when available
  const mockMetricsData = [
    { time: '00:00', requests: 120, errors: 2, latency: 45 },
    { time: '00:30', requests: 150, errors: 1, latency: 42 },
    { time: '01:00', requests: 180, errors: 3, latency: 48 },
    { time: '01:30', requests: 140, errors: 0, latency: 40 },
    { time: '02:00', requests: 200, errors: 5, latency: 50 },
  ]

  return (
    <div className="health-dashboard">
      <div className="container">
        <div className="dashboard-header">
          <h1>System Health Dashboard</h1>
          <Button variant="secondary" onClick={loadHealthData} isLoading={isLoading}>
            Refresh
          </Button>
        </div>

        {error && (
          <div className="error-message" role="alert">
            {error}
          </div>
        )}

        <div className="health-controls">
          <Card title="View Options">
            <div className="controls-grid">
              <div>
                <label htmlFor="window-minutes" className="control-label">
                  Time Window (minutes)
                </label>
                <select
                  id="window-minutes"
                  value={windowMinutes}
                  onChange={(e) => setWindowMinutes(Number(e.target.value))}
                  className="control-select"
                >
                  <option value={5}>5</option>
                  <option value={15}>15</option>
                  <option value={30}>30</option>
                  <option value={60}>60</option>
                  <option value={120}>120</option>
                  <option value={1440}>1440 (24 hours)</option>
                </select>
              </div>
              <div>
                <label className="control-label">
                  <input
                    type="checkbox"
                    checked={includeTimeline}
                    onChange={(e) => setIncludeTimeline(e.target.checked)}
                  />
                  Include Timeline
                </label>
              </div>
            </div>
          </Card>
        </div>

        <div className="health-grid">
          <Card title="Component Status" className="status-card">
            {isLoading ? (
              <p>Loading component status...</p>
            ) : components.length > 0 ? (
              <div className="components-list">
                {components.map((component) => (
                  <div
                    key={component.name}
                    className="component-item"
                    style={{ borderLeftColor: getStatusColor(component.status) }}
                  >
                    <div className="component-header">
                      <span className="component-name">{component.name}</span>
                      <span
                        className="component-status"
                        style={{ color: getStatusColor(component.status) }}
                        aria-label={`${component.name} status: ${component.status}`}
                      >
                        <span className="status-icon" aria-hidden="true">
                          {getStatusIcon(component.status)}
                        </span>
                        {component.status}
                      </span>
                    </div>
                    {component.issues && component.issues.length > 0 && (
                      <div className="component-issues">
                        <strong>Issues:</strong>
                        <ul>
                          {component.issues.map((issue, index) => (
                            <li key={index}>{issue}</li>
                          ))}
                        </ul>
                      </div>
                    )}
                    {component.log_references && component.log_references.length > 0 && (
                      <div className="component-logs">
                        <strong>Log References:</strong>
                        <ul>
                          {component.log_references.map((log, index) => (
                            <li key={index}>
                              <code>{log}</code>
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            ) : (
              <p>No component data available</p>
            )}
          </Card>

          <Card title="Request Metrics" className="metrics-card">
            <ResponsiveContainer width="100%" height={300}>
              <LineChart data={mockMetricsData}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="time" />
                <YAxis />
                <Tooltip />
                <Legend />
                <Line type="monotone" dataKey="requests" stroke="var(--color-accent)" name="Requests/sec" />
                <Line type="monotone" dataKey="errors" stroke="var(--color-error)" name="Errors/sec" />
              </LineChart>
            </ResponsiveContainer>
          </Card>

          <Card title="Latency Metrics" className="metrics-card">
            <ResponsiveContainer width="100%" height={300}>
              <LineChart data={mockMetricsData}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="time" />
                <YAxis />
                <Tooltip />
                <Legend />
                <Line type="monotone" dataKey="latency" stroke="var(--color-info)" name="Avg Latency (ms)" />
              </LineChart>
            </ResponsiveContainer>
          </Card>
        </div>

        <Card title="Performance Track Workload" className="workload-card">
          <p>Trigger a performance test with 100 concurrent clients downloading Tiny-LLM from a registry of 500 models.</p>
          <Button variant="primary" className="workload-button">
            Trigger Performance Test
          </Button>
          <p className="workload-note">
            Note: This will trigger a workload test. Results will be displayed here when available.
          </p>
        </Card>
      </div>
    </div>
  )
}


