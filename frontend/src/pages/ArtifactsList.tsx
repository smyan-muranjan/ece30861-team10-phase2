import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import Card from '../components/Card'
import Button from '../components/Button'
import Input from '../components/Input'
import Select from '../components/Select'
import { enumerateArtifacts, ArtifactMetadata, ArtifactQuery } from '../api/artifacts'
import './ArtifactsList.css'

export default function ArtifactsList() {
  const [artifacts, setArtifacts] = useState<ArtifactMetadata[]>([])
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [offset, setOffset] = useState<string | undefined>()
  const [searchName, setSearchName] = useState('*')
  const [selectedTypes, setSelectedTypes] = useState<('model' | 'dataset' | 'code')[]>([])

  useEffect(() => {
    loadArtifacts()
  }, [])

  const loadArtifacts = async (resetOffset = false) => {
    try {
      setIsLoading(true)
      setError(null)
      
      const queries: ArtifactQuery[] = [{
        name: searchName,
        types: selectedTypes.length > 0 ? selectedTypes : undefined,
      }]

      const response = await enumerateArtifacts(queries, resetOffset ? undefined : offset)
      setArtifacts(resetOffset ? response.artifacts : [...artifacts, ...response.artifacts])
      setOffset(response.offset)
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to load artifacts')
    } finally {
      setIsLoading(false)
    }
  }

  const handleSearch = () => {
    setArtifacts([])
    setOffset(undefined)
    loadArtifacts(true)
  }

  const handleLoadMore = () => {
    if (offset) {
      loadArtifacts()
    }
  }

  const handleTypeChange = (e: React.ChangeEvent<HTMLSelectElement>) => {
    const value = Array.from(e.target.selectedOptions, option => option.value as 'model' | 'dataset' | 'code')
    setSelectedTypes(value)
  }

  return (
    <div className="artifacts-list">
      <div className="container">
        <h1>Artifacts</h1>

        <Card title="Search & Filter" className="search-card">
          <div className="search-form">
            <Input
              label="Artifact Name"
              value={searchName}
              onChange={(e) => setSearchName(e.target.value)}
              placeholder="* for all"
              helperText="Use * to list all artifacts"
            />
            <Select
              label="Artifact Types"
              value={selectedTypes}
              onChange={handleTypeChange}
              multiple
              helperText="Hold Ctrl/Cmd to select multiple types"
            >
              <option value="model">Model</option>
              <option value="dataset">Dataset</option>
              <option value="code">Code</option>
            </Select>
            <Button
              variant="primary"
              onClick={handleSearch}
              isLoading={isLoading}
              className="search-button"
            >
              Search
            </Button>
          </div>
        </Card>

        {error && (
          <div className="error-message" role="alert">
            {error}
          </div>
        )}

        <Card title={`Artifacts (${artifacts.length})`} className="results-card">
          {isLoading && artifacts.length === 0 ? (
            <p>Loading artifacts...</p>
          ) : artifacts.length === 0 ? (
            <p>No artifacts found. Try adjusting your search criteria.</p>
          ) : (
            <>
              <ul className="artifacts-grid" role="list">
                {artifacts.map((artifact) => {
                  // Fallback to 'model' if type is missing (shouldn't happen)
                  const artifactType = artifact.type || 'model'
                  return (
                  <li key={artifact.id}>
                    <Link
                      to={`/artifacts/${artifactType}/${artifact.id}`}
                      className="artifact-card"
                    >
                      <div className="artifact-card-header">
                        <h3 className="artifact-card-name">{artifact.name}</h3>
                        <span className="artifact-card-type">{artifactType}</span>
                      </div>
                      <div className="artifact-card-footer">
                        <span className="artifact-card-id">ID: {artifact.id}</span>
                        <span className="artifact-card-link-text">View Details →</span>
                      </div>
                    </Link>
                  </li>
                  )
                })}
              </ul>
              {offset && (
                <div className="load-more-container">
                  <Button
                    variant="secondary"
                    onClick={handleLoadMore}
                    isLoading={isLoading}
                  >
                    Load More
                  </Button>
                </div>
              )}
            </>
          )}
        </Card>
      </div>
    </div>
  )
}


