import { useEffect, useState } from 'react'
import { useParams, Link } from 'react-router-dom'
import Card from '../components/Card'
import Button from '../components/Button'
import {
  getArtifact,
  rateArtifact,
  getLineageGraph,
  downloadArtifact,
  Artifact,
  ModelRating,
  ArtifactLineageGraph,
} from '../api/artifacts'
import LineageGraph from '../components/LineageGraph'
import './ArtifactDetail.css'

export default function ArtifactDetail() {
  const { id } = useParams<{ id: string }>()
  const [artifact, setArtifact] = useState<Artifact | null>(null)
  const [rating, setRating] = useState<ModelRating | null>(null)
  const [lineage, setLineage] = useState<ArtifactLineageGraph | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [isRatingLoading, setIsRatingLoading] = useState(false)
  const [isLineageLoading, setIsLineageLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [activeTab, setActiveTab] = useState<'details' | 'rating' | 'lineage'>('details')

  useEffect(() => {
    if (id) {
      loadArtifact()
    }
  }, [id])

  const loadArtifact = async () => {
    if (!id) return
    
    try {
      setIsLoading(true)
      setError(null)
      // Try different artifact types if needed
      const types: ('model' | 'dataset' | 'code')[] = ['model', 'dataset', 'code']
      let artifactData: Artifact | null = null
      let lastError: any = null
      
      for (const type of types) {
        try {
          artifactData = await getArtifact(type, parseInt(id))
          break
        } catch (err: any) {
          lastError = err
          continue
        }
      }
      
      if (artifactData) {
        setArtifact(artifactData)
      } else {
        setError(lastError?.response?.data?.detail || 'Failed to load artifact')
      }
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to load artifact')
    } finally {
      setIsLoading(false)
    }
  }

  const handleRate = async () => {
    if (!id || !artifact) return
    
    try {
      setIsRatingLoading(true)
      const ratingData = await rateArtifact(artifact.metadata.type, parseInt(id))
      setRating(ratingData)
      setActiveTab('rating')
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to rate artifact')
    } finally {
      setIsRatingLoading(false)
    }
  }

  const handleLoadLineage = async () => {
    if (!id || !artifact || lineage) return
    
    try {
      setIsLineageLoading(true)
      const lineageData = await getLineageGraph(artifact.metadata.type, parseInt(id))
      setLineage(lineageData)
      setActiveTab('lineage')
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to load lineage')
    } finally {
      setIsLineageLoading(false)
    }
  }

  const handleDownload = async (part?: 'weights' | 'datasets' | 'code') => {
    if (!id || !artifact) return
    
    try {
      const blob = await downloadArtifact(artifact.metadata.type, parseInt(id), part)
      const url = window.URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `${artifact.metadata.name}${part ? `-${part}` : ''}.zip`
      document.body.appendChild(a)
      a.click()
      document.body.removeChild(a)
      window.URL.revokeObjectURL(url)
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to download artifact')
    }
  }

  if (isLoading) {
    return (
      <div className="artifact-detail">
        <div className="container">
          <p>Loading artifact...</p>
        </div>
      </div>
    )
  }

  if (error && !artifact) {
    return (
      <div className="artifact-detail">
        <div className="container">
          <div className="error-message" role="alert">
            {error}
          </div>
          <Link to="/artifacts">
            <Button variant="secondary">Back to Artifacts</Button>
          </Link>
        </div>
      </div>
    )
  }

  if (!artifact) {
    return (
      <div className="artifact-detail">
        <div className="container">
          <p>Artifact not found</p>
          <Link to="/artifacts">
            <Button variant="secondary">Back to Artifacts</Button>
          </Link>
        </div>
      </div>
    )
  }

  return (
    <div className="artifact-detail">
      <div className="container">
        <div className="artifact-header">
          <Link to="/artifacts">
            <Button variant="secondary">← Back</Button>
          </Link>
          <h1>{artifact.metadata.name}</h1>
        </div>

        {error && (
          <div className="error-message" role="alert">
            {error}
          </div>
        )}

        <div className="artifact-tabs" role="tablist">
          <button
            role="tab"
            aria-selected={activeTab === 'details'}
            aria-controls="details-panel"
            id="details-tab"
            className={`tab ${activeTab === 'details' ? 'active' : ''}`}
            onClick={() => setActiveTab('details')}
          >
            Details
          </button>
          <button
            role="tab"
            aria-selected={activeTab === 'rating'}
            aria-controls="rating-panel"
            id="rating-tab"
            className={`tab ${activeTab === 'rating' ? 'active' : ''}`}
            onClick={() => setActiveTab('rating')}
          >
            Rating
          </button>
          <button
            role="tab"
            aria-selected={activeTab === 'lineage'}
            aria-controls="lineage-panel"
            id="lineage-tab"
            className={`tab ${activeTab === 'lineage' ? 'active' : ''}`}
            onClick={() => setActiveTab('lineage')}
          >
            Lineage
          </button>
        </div>

        <div className="artifact-content">
          {activeTab === 'details' && (
            <div role="tabpanel" id="details-panel" aria-labelledby="details-tab">
              <Card title="Artifact Information">
                <dl className="artifact-info">
                  <dt>ID</dt>
                  <dd>{artifact.metadata.id}</dd>
                  <dt>Type</dt>
                  <dd className="capitalize">{artifact.metadata.type}</dd>
                  <dt>URL</dt>
                  <dd>
                    <a href={artifact.data.url} target="_blank" rel="noopener noreferrer">
                      {artifact.data.url}
                    </a>
                  </dd>
                  {artifact.data.download_url && (
                    <>
                      <dt>Download URL</dt>
                      <dd>
                        <a href={artifact.data.download_url} target="_blank" rel="noopener noreferrer">
                          {artifact.data.download_url}
                        </a>
                      </dd>
                    </>
                  )}
                </dl>
                <div className="artifact-actions">
                  <Button variant="primary" onClick={handleRate} isLoading={isRatingLoading}>
                    Rate Artifact
                  </Button>
                  <Button variant="secondary" onClick={() => handleDownload()}>
                    Download Full
                  </Button>
                  <Button variant="secondary" onClick={() => handleDownload('weights')}>
                    Download Weights
                  </Button>
                  <Button variant="secondary" onClick={() => handleDownload('code')}>
                    Download Code
                  </Button>
                </div>
              </Card>
            </div>
          )}

          {activeTab === 'rating' && (
            <div role="tabpanel" id="rating-panel" aria-labelledby="rating-tab">
              {rating ? (
                <Card title="Rating Scores">
                  <div className="rating-grid">
                    <div className="rating-item">
                      <span className="rating-label">Net Score</span>
                      <span className="rating-value">{rating.net_score.toFixed(2)}</span>
                    </div>
                    <div className="rating-item">
                      <span className="rating-label">Ramp Up Time</span>
                      <span className="rating-value">{rating.ramp_up_time.toFixed(2)}</span>
                    </div>
                    <div className="rating-item">
                      <span className="rating-label">Bus Factor</span>
                      <span className="rating-value">{rating.bus_factor.toFixed(2)}</span>
                    </div>
                    <div className="rating-item">
                      <span className="rating-label">License</span>
                      <span className="rating-value">{rating.license.toFixed(2)}</span>
                    </div>
                    <div className="rating-item">
                      <span className="rating-label">Code Quality</span>
                      <span className="rating-value">{rating.code_quality.toFixed(2)}</span>
                    </div>
                    <div className="rating-item">
                      <span className="rating-label">Performance Claims</span>
                      <span className="rating-value">{rating.performance_claims.toFixed(2)}</span>
                    </div>
                    <div className="rating-item">
                      <span className="rating-label">Dataset Quality</span>
                      <span className="rating-value">{rating.dataset_quality.toFixed(2)}</span>
                    </div>
                    <div className="rating-item">
                      <span className="rating-label">Reproducibility</span>
                      <span className="rating-value">{rating.reproducibility.toFixed(2)}</span>
                    </div>
                    <div className="rating-item">
                      <span className="rating-label">Reviewedness</span>
                      <span className="rating-value">{rating.reviewedness.toFixed(2)}</span>
                    </div>
                    <div className="rating-item">
                      <span className="rating-label">Tree Score</span>
                      <span className="rating-value">{rating.tree_score.toFixed(2)}</span>
                    </div>
                  </div>
                </Card>
              ) : (
                <Card title="Rating">
                  <p>No rating available. Click "Rate Artifact" to compute scores.</p>
                  <Button variant="primary" onClick={handleRate} isLoading={isRatingLoading}>
                    Rate Artifact
                  </Button>
                </Card>
              )}
            </div>
          )}

          {activeTab === 'lineage' && (
            <div role="tabpanel" id="lineage-panel" aria-labelledby="lineage-tab">
              {lineage ? (
                <Card title="Lineage Graph">
                  <LineageGraph graph={lineage} />
                </Card>
              ) : (
                <Card title="Lineage Graph">
                  <p>Lineage graph not loaded. Click the button to load it.</p>
                  <Button
                    variant="primary"
                    onClick={handleLoadLineage}
                    isLoading={isLineageLoading}
                  >
                    Load Lineage Graph
                  </Button>
                </Card>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

