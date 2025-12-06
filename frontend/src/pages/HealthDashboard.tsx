import { useEffect, useState } from 'react'
import Card from '../components/Card'
import Button from '../components/Button'
import { getComponentHealthLegacy, HealthComponent } from '../api/health'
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
      const response = await getComponentHealthLegacy(windowMinutes, includeTimeline)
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
                    {component.metrics && Object.keys(component.metrics).length > 0 && (
                      <div className="component-metrics">
                        <strong>Metrics:</strong>
                        <ul>
                          {Object.entries(component.metrics).map(([key, value]) => (
                            <li key={key}>
                              <strong>{key.replace(/_/g, ' ')}:</strong> {
                                typeof value === 'number' 
                                  ? key.includes('bytes') 
                                    ? `${(value as number / 1024 / 1024).toFixed(2)} MB`
                                    : key.includes('ms') || key.includes('time')
                                    ? `${value} ms`
                                    : value
                                  : String(value)
                              }
                            </li>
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
            <div className="metrics-note">
              <p>Real-time request metrics require CloudWatch integration.</p>
              <p>Current component metrics are shown in the Component Status cards above.</p>
              {components.some(c => c.metrics && Object.keys(c.metrics).length > 0) && (
                <div className="current-metrics-summary">
                  <strong>Current Metrics:</strong>
                  <ul>
                    {components
                      .filter(c => c.metrics)
                      .flatMap(c => 
                        Object.entries(c.metrics || {}).map(([key, value]) => (
                          <li key={`${c.name}-${key}`}>
                            <strong>{c.name} - {key.replace(/_/g, ' ')}:</strong> {
                              typeof value === 'number' 
                                ? key.includes('bytes') 
                                  ? `${(value / 1024 / 1024).toFixed(2)} MB`
                                  : key.includes('ms') || key.includes('time')
                                  ? `${value} ms`
                                  : value
                                : String(value)
                            }
                          </li>
                        ))
                      )}
                  </ul>
                </div>
              )}
            </div>
          </Card>

          <Card title="Latency Metrics" className="metrics-card">
            <div className="metrics-note">
              <p>Real-time latency metrics require CloudWatch integration.</p>
              <p>Component response times are shown in the Component Status cards above.</p>
              {components.some(c => c.metrics?.response_time_ms) && (
                <div className="current-metrics-summary">
                  <strong>Current Response Times:</strong>
                  <ul>
                    {components
                      .filter(c => c.metrics?.response_time_ms)
                      .map(c => (
                        <li key={c.name}>
                          <strong>{c.name}:</strong> {c.metrics?.response_time_ms} ms
                        </li>
                      ))}
                  </ul>
                </div>
              )}
            </div>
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


