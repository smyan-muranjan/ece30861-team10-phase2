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
  const { id, type } = useParams<{ id: string; type: string }>()
  const [artifact, setArtifact] = useState<Artifact | null>(null)
  const [rating, setRating] = useState<ModelRating | null>(null)
  const [lineage, setLineage] = useState<ArtifactLineageGraph | null>(null)
  const [readme, setReadme] = useState<string | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [isRatingLoading, setIsRatingLoading] = useState(false)
  const [isLineageLoading, setIsLineageLoading] = useState(false)
  const [isReadmeLoading, setIsReadmeLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [activeTab, setActiveTab] = useState<'details' | 'rating' | 'lineage'>('details')

  useEffect(() => {
    if (id && type) {
      loadArtifact()
    }
  }, [id, type])

  const loadArtifact = async () => {
    if (!id || !type) return
    
    try {
      setIsLoading(true)
      setError(null)
      
      // Validate type
      if (!['model', 'dataset', 'code'].includes(type)) {
        setError(`Invalid artifact type: ${type}`)
        return
      }
      
      const artifactData = await getArtifact(
        type as 'model' | 'dataset' | 'code',
        parseInt(id)
      )
      setArtifact(artifactData)
      
      // Load README if available
      if (artifactData.data.url) {
        loadReadme(artifactData.data.url)
      }
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to load artifact')
    } finally {
      setIsLoading(false)
    }
  }

  const loadReadme = async (url: string) => {
    try {
      setIsReadmeLoading(true)
      // Try to fetch README from the source URL
      // For GitHub: fetch from raw.githubusercontent.com
      // For HuggingFace: fetch from huggingface.co
      let readmeUrl = ''
      
      if (url.includes('github.com')) {
        // Convert GitHub URL to raw content URL
        const match = url.match(/github\.com\/([^\/]+)\/([^\/]+)/)
        if (match) {
          const [, owner, repo] = match
          readmeUrl = `https://raw.githubusercontent.com/${owner}/${repo}/main/README.md`
        }
      } else if (url.includes('huggingface.co')) {
        // HuggingFace README is at /resolve/main/README.md
        readmeUrl = url.replace(/\/$/, '') + '/resolve/main/README.md'
      }
      
      if (readmeUrl) {
        const response = await fetch(readmeUrl)
        if (response.ok) {
          const text = await response.text()
          setReadme(text)
        } else {
          setReadme(null)
        }
      } else {
        setReadme(null)
      }
    } catch (err) {
      // README loading is optional, don't show error
      setReadme(null)
    } finally {
      setIsReadmeLoading(false)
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
                  {artifact.metadata.type === 'model' && (
                    <Button variant="primary" onClick={handleRate} isLoading={isRatingLoading}>
                      {rating ? 'Refresh Rating' : 'Rate Artifact'}
                    </Button>
                  )}
                  <Button variant="secondary" onClick={() => handleDownload()}>
                    Download Full
                  </Button>
                  {artifact.metadata.type === 'model' && (
                    <>
                      <Button variant="secondary" onClick={() => handleDownload('weights')}>
                        Download Weights
                      </Button>
                      <Button variant="secondary" onClick={() => handleDownload('code')}>
                        Download Code
                      </Button>
                    </>
                  )}
                </div>
              </Card>
              
              {readme !== null && (
                <Card title="README" className="readme-card">
                  {isReadmeLoading ? (
                    <p>Loading README...</p>
                  ) : readme ? (
                    <div className="readme-content">
                      <pre className="readme-text" aria-label="README content">{readme}</pre>
                    </div>
                  ) : (
                    <p className="readme-unavailable">README not available for this artifact.</p>
                  )}
                </Card>
              )}
              
              {artifact.metadata.type === 'model' && rating && (
                <Card title="Quick Score Summary" className="quick-score-card">
                  <div className="quick-score-grid">
                    <div className="quick-score-item highlight">
                      <span className="quick-score-label">Net Score</span>
                      <span className="quick-score-value" aria-label={`Net Score: ${rating.net_score.toFixed(3)}`}>
                        {rating.net_score.toFixed(3)}
                      </span>
                    </div>
                    <div className="quick-score-item">
                      <span className="quick-score-label">Ramp Up</span>
                      <span className="quick-score-value">{rating.ramp_up_time.toFixed(2)}</span>
                    </div>
                    <div className="quick-score-item">
                      <span className="quick-score-label">Bus Factor</span>
                      <span className="quick-score-value">{rating.bus_factor.toFixed(2)}</span>
                    </div>
                    <div className="quick-score-item">
                      <span className="quick-score-label">License</span>
                      <span className="quick-score-value">{rating.license.toFixed(2)}</span>
                    </div>
                  </div>
                  <p className="quick-score-note">
                    View all sub-scores in the <button 
                      className="link-button" 
                      onClick={() => setActiveTab('rating')}
                      aria-label="Go to Rating tab"
                    >
                      Rating tab
                    </button>
                  </p>
                </Card>
              )}
            </div>
          )}

          {activeTab === 'rating' && (
            <div role="tabpanel" id="rating-panel" aria-labelledby="rating-tab">
              {rating ? (
                <>
                  <Card title="Overall Score">
                    <div className="net-score-display">
                      <div className="net-score-value" aria-label={`Net Score: ${rating.net_score.toFixed(3)}`}>
                        {rating.net_score.toFixed(3)}
                      </div>
                      <div className="net-score-label">Net Score</div>
                      <div className="net-score-latency">
                        Computed in {rating.net_score_latency.toFixed(3)}s
                      </div>
                    </div>
                  </Card>
                  
                  <Card title="Sub-Scores">
                    <div className="rating-sections">
                      <section className="rating-section" aria-labelledby="phase1-scores">
                        <h3 id="phase1-scores">Phase 1 Metrics</h3>
                        <div className="rating-grid">
                          <div className="rating-item">
                            <span className="rating-label">Ramp Up Time</span>
                            <span className="rating-value">{rating.ramp_up_time.toFixed(2)}</span>
                            <span className="rating-latency">{rating.ramp_up_time_latency.toFixed(3)}s</span>
                          </div>
                          <div className="rating-item">
                            <span className="rating-label">Bus Factor</span>
                            <span className="rating-value">{rating.bus_factor.toFixed(2)}</span>
                            <span className="rating-latency">{rating.bus_factor_latency.toFixed(3)}s</span>
                          </div>
                          <div className="rating-item">
                            <span className="rating-label">License</span>
                            <span className="rating-value">{rating.license.toFixed(2)}</span>
                            <span className="rating-latency">{rating.license_latency.toFixed(3)}s</span>
                          </div>
                          <div className="rating-item">
                            <span className="rating-label">Performance Claims</span>
                            <span className="rating-value">{rating.performance_claims.toFixed(2)}</span>
                            <span className="rating-latency">{rating.performance_claims_latency.toFixed(3)}s</span>
                          </div>
                          <div className="rating-item">
                            <span className="rating-label">Dataset & Code Score</span>
                            <span className="rating-value">{rating.dataset_and_code_score.toFixed(2)}</span>
                            <span className="rating-latency">{rating.dataset_and_code_score_latency.toFixed(3)}s</span>
                          </div>
                        </div>
                      </section>
                      
                      <section className="rating-section" aria-labelledby="phase2-scores">
                        <h3 id="phase2-scores">Phase 2 Metrics</h3>
                        <div className="rating-grid">
                          <div className="rating-item">
                            <span className="rating-label">Dataset Quality</span>
                            <span className="rating-value">{rating.dataset_quality.toFixed(2)}</span>
                            <span className="rating-latency">{rating.dataset_quality_latency.toFixed(3)}s</span>
                          </div>
                          <div className="rating-item">
                            <span className="rating-label">Code Quality</span>
                            <span className="rating-value">{rating.code_quality.toFixed(2)}</span>
                            <span className="rating-latency">{rating.code_quality_latency.toFixed(3)}s</span>
                          </div>
                          <div className="rating-item">
                            <span className="rating-label">Reproducibility</span>
                            <span className="rating-value">{rating.reproducibility.toFixed(2)}</span>
                            <span className="rating-latency">{rating.reproducibility_latency.toFixed(3)}s</span>
                          </div>
                          <div className="rating-item">
                            <span className="rating-label">Reviewedness</span>
                            <span className="rating-value">
                              {rating.reviewedness === -1 ? 'N/A' : rating.reviewedness.toFixed(2)}
                            </span>
                            <span className="rating-latency">{rating.reviewedness_latency.toFixed(3)}s</span>
                          </div>
                          <div className="rating-item">
                            <span className="rating-label">Tree Score</span>
                            <span className="rating-value">{rating.tree_score.toFixed(2)}</span>
                            <span className="rating-latency">{rating.tree_score_latency.toFixed(3)}s</span>
                          </div>
                        </div>
                      </section>
                      
                      <section className="rating-section" aria-labelledby="size-scores">
                        <h3 id="size-scores">Size Scores (by Deployment Target)</h3>
                        <div className="rating-grid">
                          <div className="rating-item">
                            <span className="rating-label">Raspberry Pi</span>
                            <span className="rating-value">{rating.size_score.raspberry_pi.toFixed(2)}</span>
                          </div>
                          <div className="rating-item">
                            <span className="rating-label">Jetson Nano</span>
                            <span className="rating-value">{rating.size_score.jetson_nano.toFixed(2)}</span>
                          </div>
                          <div className="rating-item">
                            <span className="rating-label">Desktop PC</span>
                            <span className="rating-value">{rating.size_score.desktop_pc.toFixed(2)}</span>
                          </div>
                          <div className="rating-item">
                            <span className="rating-label">AWS Server</span>
                            <span className="rating-value">{rating.size_score.aws_server.toFixed(2)}</span>
                          </div>
                        </div>
                        <div className="size-score-latency">
                          Computed in {rating.size_score_latency.toFixed(3)}s
                        </div>
                      </section>
                    </div>
                  </Card>
                </>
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

