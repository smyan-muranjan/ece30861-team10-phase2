import React, { useState, useEffect } from 'react';
import { searchArtifacts } from '../api/apiClient';
import './ArtifactList.css';

const ArtifactList = ({ onArtifactSelect, refreshTrigger }) => {
  const [artifacts, setArtifacts] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [selectedId, setSelectedId] = useState(null);

  useEffect(() => {
    loadArtifacts();
  }, [refreshTrigger]);

  const loadArtifacts = async () => {
    setLoading(true);
    setError('');
    
    try {
      // Search for all artifacts using wildcard
      const result = await searchArtifacts([{ name: '*' }]);
      setArtifacts(result || []);
    } catch (err) {
      setError('Failed to load artifacts');
      console.error('Error loading artifacts:', err);
    } finally {
      setLoading(false);
    }
  };

  const handleSelectArtifact = (artifact) => {
    setSelectedId(artifact.id);
    onArtifactSelect(artifact);
  };

  const getArtifactIcon = (type) => {
    switch (type) {
      case 'model':
        return '🤖';
      case 'dataset':
        return '📊';
      case 'code':
        return '💻';
      default:
        return '📦';
    }
  };

  const getTypeColor = (type) => {
    switch (type) {
      case 'model':
        return '#667eea';
      case 'dataset':
        return '#f6ad55';
      case 'code':
        return '#48bb78';
      default:
        return '#718096';
    }
  };

  return (
    <div className="artifact-list-card">
      <div className="list-header">
        <h2>📋 Artifacts</h2>
        <button onClick={loadArtifacts} className="btn-refresh" disabled={loading}>
          🔄
        </button>
      </div>

      {loading && (
        <div className="loading-state">
          <div className="spinner"></div>
          <p>Loading artifacts...</p>
        </div>
      )}

      {error && (
        <div className="error-state">
          <p>{error}</p>
          <button onClick={loadArtifacts} className="btn-retry">
            Try Again
          </button>
        </div>
      )}

      {!loading && !error && artifacts.length === 0 && (
        <div className="empty-list">
          <p>No artifacts yet</p>
          <small>Upload an artifact to get started</small>
        </div>
      )}

      {!loading && !error && artifacts.length > 0 && (
        <div className="artifact-list">
          {artifacts.map((artifact) => (
            <div
              key={artifact.id}
              className={`artifact-item ${selectedId === artifact.id ? 'selected' : ''}`}
              onClick={() => handleSelectArtifact(artifact)}
            >
              <div className="artifact-icon">
                {getArtifactIcon(artifact.type)}
              </div>
              <div className="artifact-info">
                <div className="artifact-name">{artifact.name}</div>
                <div className="artifact-meta">
                  <span 
                    className="artifact-type"
                    style={{ backgroundColor: `${getTypeColor(artifact.type)}20`, color: getTypeColor(artifact.type) }}
                  >
                    {artifact.type}
                  </span>
                  <span className="artifact-id">ID: {artifact.id}</span>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};

export default ArtifactList;

