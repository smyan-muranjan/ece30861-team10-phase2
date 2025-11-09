import React, { useState } from 'react';
import './App.css';
import ArtifactUpload from './components/ArtifactUpload';
import LineageGraph from './components/LineageGraph';
import ArtifactList from './components/ArtifactList';

function App() {
  const [selectedArtifact, setSelectedArtifact] = useState(null);
  const [refreshTrigger, setRefreshTrigger] = useState(0);

  const handleUploadSuccess = () => {
    setRefreshTrigger(prev => prev + 1);
  };

  const handleArtifactSelect = (artifact) => {
    setSelectedArtifact(artifact);
  };

  return (
    <div className="App">
      <header className="App-header">
        <h1>🤖 Model Registry</h1>
        <p>ECE 461 - Trustworthy Model Registry</p>
      </header>

      <div className="container">
        <div className="sidebar">
          <ArtifactUpload onUploadSuccess={handleUploadSuccess} />
          <ArtifactList 
            onArtifactSelect={handleArtifactSelect}
            refreshTrigger={refreshTrigger}
          />
        </div>

        <div className="main-content">
          {selectedArtifact ? (
            <LineageGraph artifact={selectedArtifact} />
          ) : (
            <div className="empty-state">
              <h2>👈 Select an artifact to view its lineage graph</h2>
              <p>Upload a model artifact or select one from the list</p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

export default App;

