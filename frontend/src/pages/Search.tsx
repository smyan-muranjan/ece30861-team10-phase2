import { useState } from 'react'
import { Link } from 'react-router-dom'
import Card from '../components/Card'
import Button from '../components/Button'
import Input from '../components/Input'
import { searchByRegex, ArtifactMetadata, rateArtifact } from '../api/artifacts'
import './Search.css'

interface SearchResult extends ArtifactMetadata {
  netScore?: number | null
  isLoadingScore?: boolean
}

export default function Search() {
  const [regex, setRegex] = useState('')
  const [results, setResults] = useState<SearchResult[]>([])
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [hasSearched, setHasSearched] = useState(false)

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!regex.trim()) {
      setError('Please enter a search pattern')
      return
    }

    try {
      setIsLoading(true)
      setError(null)
      setHasSearched(true)
      const searchResults = await searchByRegex(regex.trim())
      // Initialize results with netScore as undefined (will load on demand)
      const resultsWithScores: SearchResult[] = searchResults.map(artifact => ({
        ...artifact,
        netScore: undefined,
        isLoadingScore: false
      }))
      setResults(resultsWithScores)
      
      // Load Net Scores for model artifacts
      loadNetScores(resultsWithScores)
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Search failed')
      setResults([])
    } finally {
      setIsLoading(false)
    }
  }

  const loadNetScores = async (artifacts: SearchResult[]) => {
    // Only load scores for model artifacts
    const modelArtifacts = artifacts.filter(a => a.type === 'model')
    
    // Update loading state
    setResults(prev => prev.map(r => {
      const artifact = modelArtifacts.find(a => a.id === r.id)
      return artifact ? { ...r, isLoadingScore: true } : r
    }))

    // Load scores in parallel (with error handling)
    const scorePromises = modelArtifacts.map(async (artifact) => {
      try {
        const rating = await rateArtifact('model', artifact.id)
        return { id: artifact.id, netScore: rating.net_score }
      } catch (err) {
        // If rating fails, return null (artifact may not be rated yet)
        return { id: artifact.id, netScore: null }
      }
    })

    const scores = await Promise.all(scorePromises)
    
    // Update results with scores
    setResults(prev => prev.map(r => {
      const scoreData = scores.find(s => s.id === r.id)
      if (scoreData) {
        return { ...r, netScore: scoreData.netScore, isLoadingScore: false }
      }
      return r
    }))
  }

  return (
    <div className="search-page">
      <div className="container">
        <h1>Search Artifacts</h1>

        <Card title="Regular Expression Search">
          <form onSubmit={handleSearch} className="search-form">
            <Input
              label="Search Pattern (Regex)"
              value={regex}
              onChange={(e) => setRegex(e.target.value)}
              placeholder="e.g., ^bert|.*transformer.*|model-.*"
              required
              helperText="Enter a regular expression pattern to search artifact names and model cards"
            />
            <Button
              type="submit"
              variant="primary"
              isLoading={isLoading}
              className="search-button"
            >
              Search
            </Button>
          </form>

          {error && (
            <div className="error-message" role="alert">
              {error}
            </div>
          )}
        </Card>

        <Card title={`Search Results (${results.length})`} className="results-card">
          {!hasSearched ? (
            <p>Enter a search pattern and click "Search" to find artifacts.</p>
          ) : isLoading ? (
            <p>Searching...</p>
          ) : results.length === 0 ? (
            <p>No artifacts found matching your search pattern.</p>
          ) : (
            <ul className="search-results" role="list">
              {results.map((artifact) => {
                const artifactType = artifact.type || 'model'
                return (
                  <li key={artifact.id} className="search-result-item">
                    <Link
                      to={`/artifacts/${artifactType}/${artifact.id}`}
                      className="search-result-link"
                      aria-label={`View details for ${artifact.name} (${artifactType})`}
                    >
                      <div className="search-result-header">
                        <span className="search-result-name">{artifact.name}</span>
                        <div className="search-result-badges">
                          <span className="search-result-type">{artifactType}</span>
                          {artifactType === 'model' && (
                            <span className="search-result-score" aria-label={`Net Score: ${artifact.netScore !== null && artifact.netScore !== undefined ? artifact.netScore.toFixed(2) : 'Not available'}`}>
                              {artifact.isLoadingScore ? (
                                <span className="score-loading">Loading...</span>
                              ) : artifact.netScore !== null && artifact.netScore !== undefined ? (
                                <>
                                  <span className="score-label">Net Score:</span>
                                  <span className="score-value">{artifact.netScore.toFixed(2)}</span>
                                </>
                              ) : (
                                <span className="score-unavailable">Score N/A</span>
                              )}
                            </span>
                          )}
                        </div>
                      </div>
                      <div className="search-result-footer">
                        <span className="search-result-id">ID: {artifact.id}</span>
                        <span className="search-result-link-text">View Details →</span>
                      </div>
                    </Link>
                  </li>
                )
              })}
            </ul>
          )}
        </Card>

        <Card title="Search Tips" className="tips-card">
          <ul className="tips-list">
            <li>
              <strong>Simple text:</strong> <code>bert</code> - finds all artifacts containing "bert"
            </li>
            <li>
              <strong>Start of name:</strong> <code>^bert</code> - finds artifacts starting with "bert"
            </li>
            <li>
              <strong>End of name:</strong> <code>transformer$</code> - finds artifacts ending with "transformer"
            </li>
            <li>
              <strong>Multiple patterns:</strong> <code>bert|gpt|llama</code> - finds artifacts matching any pattern
            </li>
            <li>
              <strong>Wildcard:</strong> <code>.*model.*</code> - finds artifacts with "model" anywhere in the name
            </li>
            <li>
              <strong>Character class:</strong> <code>[0-9]+</code> - finds artifacts with numbers
            </li>
          </ul>
        </Card>
      </div>
    </div>
  )
}


