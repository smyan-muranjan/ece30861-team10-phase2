import React, { useState } from 'react';
import { uploadArtifact } from '../api/apiClient';
import './ArtifactUpload.css';

const ArtifactUpload = ({ onUploadSuccess }) => {
  const [artifactType, setArtifactType] = useState('model');
  const [url, setUrl] = useState('');
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState({ type: '', text: '' });

  const handleSubmit = async (e) => {
    e.preventDefault();
    
    if (!url.trim()) {
      setMessage({ type: 'error', text: 'Please enter a URL' });
      return;
    }

    setLoading(true);
    setMessage({ type: '', text: '' });

    try {
      const result = await uploadArtifact(artifactType, url);
      setMessage({ 
        type: 'success', 
        text: `Successfully uploaded ${result.metadata?.name || 'artifact'}!` 
      });
      setUrl('');
      
      // Notify parent component of successful upload
      if (onUploadSuccess) {
        onUploadSuccess(result);
      }
    } catch (error) {
      const errorMessage = error.response?.data?.error || error.message || 'Upload failed';
      setMessage({ type: 'error', text: errorMessage });
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="upload-card">
      <h2>📤 Upload Artifact</h2>
      <form onSubmit={handleSubmit} className="upload-form">
        <div className="form-group">
          <label htmlFor="artifactType">Artifact Type</label>
          <select
            id="artifactType"
            value={artifactType}
            onChange={(e) => setArtifactType(e.target.value)}
            className="form-select"
          >
            <option value="model">Model</option>
            <option value="dataset">Dataset</option>
            <option value="code">Code</option>
          </select>
        </div>

        <div className="form-group">
          <label htmlFor="url">URL</label>
          <input
            type="text"
            id="url"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="https://huggingface.co/..."
            className="form-input"
            disabled={loading}
          />
          <small className="form-hint">
            Enter a HuggingFace or GitHub URL
          </small>
        </div>

        <button 
          type="submit" 
          className="btn-primary"
          disabled={loading}
        >
          {loading ? 'Uploading...' : 'Upload'}
        </button>

        {message.text && (
          <div className={`message ${message.type}`}>
            {message.text}
          </div>
        )}
      </form>

      <div className="examples">
        <p><strong>Example URLs:</strong></p>
        <ul>
          <li>HuggingFace Model: <code>https://huggingface.co/google-bert/bert-base-uncased</code></li>
          <li>GitHub Repo: <code>https://github.com/openai/whisper</code></li>
        </ul>
      </div>
    </div>
  );
};

export default ArtifactUpload;

