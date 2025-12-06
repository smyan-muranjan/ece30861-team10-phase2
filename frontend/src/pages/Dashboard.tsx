import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import Card from '../components/Card'
import Button from '../components/Button'
import { enumerateArtifacts, ArtifactMetadata } from '../api/artifacts'
import { getComponentHealthLegacy, HealthComponent } from '../api/health'
import './Dashboard.css'

export default function Dashboard() {
  const [recentArtifacts, setRecentArtifacts] = useState<ArtifactMetadata[]>([])
  const [healthStatus, setHealthStatus] = useState<HealthComponent[]>([])
  const [isLoading, setIsLoading] = useState(true)

  useEffect(() => {
    loadDashboardData()
  }, [])

  const loadDashboardData = async () => {
    try {
      setIsLoading(true)
      // Get recent artifacts
      const artifactsResponse = await enumerateArtifacts([{ name: '*' }])
      setRecentArtifacts(artifactsResponse.artifacts.slice(0, 5))

      // Get health status (using legacy function for compatibility)
      const healthResponse = await getComponentHealthLegacy(60, false)
      setHealthStatus(healthResponse.components || [])
    } catch (error) {
      console.error('Failed to load dashboard data:', error)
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

  return (
    <div className="dashboard">
      <div className="container">
        <h1>Dashboard</h1>
        
        <div className="dashboard-grid">
          <Card title="Quick Actions" className="dashboard-card">
            <div className="quick-actions">
              <Link to="/upload">
                <Button variant="primary" className="action-button">
                  Upload Artifact
                </Button>
              </Link>
              <Link to="/artifacts">
                <Button variant="secondary" className="action-button">
                  Browse Artifacts
                </Button>
              </Link>
              <Link to="/search">
                <Button variant="secondary" className="action-button">
                  Search Models
                </Button>
              </Link>
            </div>
          </Card>

          <Card title="System Health" className="dashboard-card">
            {isLoading ? (
              <p>Loading health status...</p>
            ) : healthStatus.length > 0 ? (
              <ul className="health-list" role="list">
                {healthStatus.map((component) => (
                  <li key={component.name} className="health-item">
                    <span className="health-name">{component.name}</span>
                    <span
                      className="health-status"
                      style={{ color: getStatusColor(component.status) }}
                      aria-label={`${component.name} status: ${component.status}`}
                    >
                      {component.status}
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <p>No health data available</p>
            )}
            <div className="card-footer">
              <Link to="/health">
                <Button variant="secondary" className="view-details-button">
                  View Details
                </Button>
              </Link>
            </div>
          </Card>

          <Card title="Recent Artifacts" className="dashboard-card">
            {isLoading ? (
              <p>Loading artifacts...</p>
            ) : recentArtifacts.length > 0 ? (
              <ul className="artifact-list" role="list">
                {recentArtifacts.map((artifact) => {
                  const artifactType = artifact.type || 'model'
                  return (
                  <li key={artifact.id} className="artifact-item">
                    <Link
                      to={`/artifacts/${artifactType}/${artifact.id}`}
                      className="artifact-link"
                    >
                      <span className="artifact-name">{artifact.name}</span>
                      <span className="artifact-type">{artifactType}</span>
                    </Link>
                  </li>
                  )
                })}
              </ul>
            ) : (
              <p>No artifacts yet. Upload your first artifact to get started.</p>
            )}
            <div className="card-footer">
              <Link to="/artifacts">
                <Button variant="secondary" className="view-all-button">
                  View All
                </Button>
              </Link>
            </div>
          </Card>
        </div>
      </div>
    </div>
  )
}


