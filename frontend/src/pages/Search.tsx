import { useState } from 'react'
import { Link } from 'react-router-dom'
import Card from '../components/Card'
import Button from '../components/Button'
import Input from '../components/Input'
import { searchByRegex, ArtifactMetadata } from '../api/artifacts'
import './Search.css'

export default function Search() {
  const [regex, setRegex] = useState('')
  const [results, setResults] = useState<ArtifactMetadata[]>([])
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
      setResults(searchResults)
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Search failed')
      setResults([])
    } finally {
      setIsLoading(false)
    }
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
                    >
                      <div className="search-result-header">
                        <span className="search-result-name">{artifact.name}</span>
                        <span className="search-result-type">{artifactType}</span>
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


