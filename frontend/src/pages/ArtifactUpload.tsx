import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import Card from '../components/Card'
import Button from '../components/Button'
import Input from '../components/Input'
import Select from '../components/Select'
import Textarea from '../components/Textarea'
import { createArtifact, ArtifactData } from '../api/artifacts'
import './ArtifactUpload.css'

export default function ArtifactUpload() {
  const navigate = useNavigate()
  const [artifactType, setArtifactType] = useState<'model' | 'dataset' | 'code'>('model')
  const [url, setUrl] = useState('')
  const [downloadUrl, setDownloadUrl] = useState('')
  const [jsProgram, setJsProgram] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<{ id: number; name: string } | null>(null)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    setSuccess(null)

    if (!url.trim()) {
      setError('URL is required')
      return
    }

    try {
      setIsLoading(true)
      const artifactData: ArtifactData = {
        url: url.trim(),
        download_url: downloadUrl.trim() || undefined,
        JSProgram: jsProgram.trim() || undefined,
      }

      const artifact = await createArtifact(artifactType, artifactData)
      setSuccess({
        id: artifact.metadata.id,
        name: artifact.metadata.name,
      })

      // Reset form
      setUrl('')
      setDownloadUrl('')
      setJsProgram('')

      // Navigate to artifact detail after a delay
      setTimeout(() => {
        navigate(`/artifacts/${artifact.metadata.type}/${artifact.metadata.id}`)
      }, 2000)
    } catch (err: any) {
      // Check for timeout errors
      if (err.name === 'TimeoutError' || err.message?.includes('timeout') || err.code === 'ECONNABORTED') {
        setError('The upload is taking longer than expected. The download may still be in progress on the server. Please check the artifact list in a few minutes or try again later.')
        setIsLoading(false)
        return
      }
      
      // Check for 409 Conflict (artifact already exists)
      const statusCode = err.response?.status
      const errorDetail = err.response?.data?.detail || ''
      
      if (statusCode === 409 || errorDetail.includes('409') || errorDetail.toLowerCase().includes('conflict')) {
        setError('This artifact already exists in the registry. Each artifact can only be uploaded once.')
      } else {
        setError(errorDetail || 'Failed to upload artifact')
      }
    } finally {
      setIsLoading(false)
    }
  }

  const handleHuggingFaceIngest = async () => {
    setError(null)
    setSuccess(null)

    if (!url.trim()) {
      setError('HuggingFace model ID is required')
      return
    }

    try {
      setIsLoading(true)
      // Extract model ID from URL if full URL provided
      const modelId = url.includes('huggingface.co')
        ? url.split('huggingface.co/')[1]?.split('/')[0] + '/' + url.split('huggingface.co/')[1]?.split('/')[1]?.split('?')[0]
        : url.trim()

      const { ingestFromHuggingFace } = await import('../api/artifacts')
      const result = await ingestFromHuggingFace(modelId)
      
      if (result.ingest_status === 'success') {
        setSuccess({
          id: result.artifact_id,
          name: result.name || modelId,
        })
        setTimeout(() => {
          navigate(`/artifacts/model/${result.artifact_id}`)
        }, 2000)
      } else {
        setError(result.reason || 'Ingest failed')
      }
    } catch (err: any) {
      // Check for timeout errors
      if (err.name === 'TimeoutError' || err.message?.includes('timeout') || err.code === 'ECONNABORTED') {
        setError('The ingestion is taking longer than expected. The download may still be in progress on the server. Please check the artifact list in a few minutes or try again later.')
        setIsLoading(false)
        return
      }
      
      // Check for 409 Conflict (artifact already exists)
      const statusCode = err.response?.status
      const errorDetail = err.response?.data?.detail || ''
      
      if (statusCode === 409 || errorDetail.includes('409') || errorDetail.toLowerCase().includes('conflict')) {
        setError('This artifact already exists in the registry. Each artifact can only be uploaded once.')
      } else {
        setError(errorDetail || 'Failed to ingest from HuggingFace')
      }
    } finally {
      setIsLoading(false)
    }
  }

  return (
    <div className="artifact-upload">
      <div className="container">
        <h1>Upload Artifact</h1>

        <Card title="Upload New Artifact">
          <form onSubmit={handleSubmit} className="upload-form">
            <Select
              label="Artifact Type"
              value={artifactType}
              onChange={(e) => setArtifactType(e.target.value as 'model' | 'dataset' | 'code')}
              required
            >
              <option value="model">Model</option>
              <option value="dataset">Dataset</option>
              <option value="code">Code</option>
            </Select>

            <Input
              label="Source URL"
              type="url"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="https://github.com/user/repo or https://huggingface.co/user/model"
              required
              helperText="URL to the artifact source (GitHub, HuggingFace, etc.)"
            />

            <Input
              label="Download URL (Optional)"
              type="url"
              value={downloadUrl}
              onChange={(e) => setDownloadUrl(e.target.value)}
              placeholder="Direct download link for stored artifact bundle"
              helperText="Optional direct download link"
            />

            <Textarea
              label="JavaScript Program (Optional)"
              value={jsProgram}
              onChange={(e) => setJsProgram(e.target.value)}
              placeholder="JavaScript program for sensitive models"
              rows={5}
              helperText="Optional JavaScript program for sensitive models"
            />

            {error && (
              <div className="error-message" role="alert">
                {error}
                {error.includes('taking longer') && (
                  <div style={{ marginTop: '10px', fontSize: '0.9em', color: 'var(--color-text-muted)' }}>
                    💡 Tip: Large models can take 10-20 minutes to download. You can check the Artifacts page to see if the upload completed.
                  </div>
                )}
              </div>
            )}

            {success && (
              <div className="success-message" role="alert">
                <p>Artifact uploaded successfully!</p>
                <p>
                  <strong>ID:</strong> {success.id} | <strong>Name:</strong> {success.name}
                </p>
                <p>Redirecting to artifact details...</p>
              </div>
            )}

            <div className="form-actions">
              <Button
                type="submit"
                variant="primary"
                isLoading={isLoading}
                disabled={!!success}
              >
                Upload Artifact
              </Button>
              {artifactType === 'model' && (
                <Button
                  type="button"
                  variant="secondary"
                  onClick={handleHuggingFaceIngest}
                  isLoading={isLoading}
                  disabled={!!success}
                >
                  Ingest from HuggingFace
                </Button>
              )}
            </div>
          </form>
        </Card>

        <Card title="Upload Instructions" className="instructions-card">
          <ol className="instructions-list">
            <li>Select the artifact type (Model, Dataset, or Code)</li>
            <li>Provide the source URL (GitHub repository or HuggingFace model)</li>
            <li>Optionally provide a direct download URL if the artifact is already packaged</li>
            <li>For HuggingFace models, you can use the "Ingest from HuggingFace" button which will automatically fetch and validate the model</li>
            <li>Click "Upload Artifact" to create the artifact in the registry</li>
          </ol>
        </Card>
      </div>
    </div>
  )
}


