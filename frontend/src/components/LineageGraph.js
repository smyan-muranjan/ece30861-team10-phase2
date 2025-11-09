import React, { useState, useEffect } from 'react';
import ReactFlow, { 
  MiniMap, 
  Controls, 
  Background,
  useNodesState,
  useEdgesState
} from 'react-flow-renderer';
import { getArtifactLineage, getArtifactRating } from '../api/apiClient';
import './LineageGraph.css';

const LineageGraph = ({ artifact }) => {
  const [nodes, setNodes, onNodesChange] = useNodesState([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [rating, setRating] = useState(null);
  const [showRating, setShowRating] = useState(false);

  useEffect(() => {
    if (artifact && artifact.type === 'model') {
      loadLineageData();
    } else {
      setError('Lineage graphs are only available for model artifacts');
      setNodes([]);
      setEdges([]);
    }
  }, [artifact]);

  const loadLineageData = async () => {
    setLoading(true);
    setError('');
    
    try {
      // Load lineage graph
      const lineageData = await getArtifactLineage(artifact.id);
      
      // Convert API response to ReactFlow format
      const flowNodes = lineageData.nodes.map((node, index) => ({
        id: String(node.artifact_id),
        data: { 
          label: (
            <div className="node-content">
              <div className="node-name">{node.name}</div>
              <div className="node-source">{node.source}</div>
            </div>
          )
        },
        position: { x: index * 250, y: Math.sin(index) * 100 + 200 },
        style: {
          background: 'linear-gradient(135deg, #667eea 0%, #764ba2 100%)',
          color: 'white',
          border: '2px solid #5568d3',
          borderRadius: '8px',
          padding: '10px',
          fontSize: '12px',
          width: 180
        }
      }));

      const flowEdges = lineageData.edges.map(edge => ({
        id: `${edge.from_node_artifact_id}-${edge.to_node_artifact_id}`,
        source: String(edge.from_node_artifact_id),
        target: String(edge.to_node_artifact_id),
        label: edge.relationship,
        type: 'smoothstep',
        animated: true,
        style: { stroke: '#667eea', strokeWidth: 2 },
        labelStyle: { fill: '#4a5568', fontWeight: 600, fontSize: 11 },
        labelBgStyle: { fill: 'white', fillOpacity: 0.9 }
      }));

      setNodes(flowNodes);
      setEdges(flowEdges);

      // Load rating data
      try {
        const ratingData = await getArtifactRating(artifact.id);
        setRating(ratingData);
      } catch (ratingError) {
        console.error('Failed to load rating:', ratingError);
        // Don't show error for rating, it's optional
      }
    } catch (err) {
      setError(err.response?.data?.error || 'Failed to load lineage data');
      console.error('Error loading lineage:', err);
    } finally {
      setLoading(false);
    }
  };

  if (loading) {
    return (
      <div className="lineage-container">
        <div className="loading-state">
          <div className="spinner"></div>
          <p>Loading lineage graph...</p>
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="lineage-container">
        <div className="error-state">
          <h3>⚠️ {error}</h3>
          {artifact && artifact.type !== 'model' && (
            <p>Select a model artifact to view its lineage graph</p>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="lineage-container">
      <div className="lineage-header">
        <div>
          <h2>🔗 Lineage Graph</h2>
          <p className="artifact-title">{artifact.name}</p>
        </div>
        {rating && (
          <button 
            className="btn-rating"
            onClick={() => setShowRating(!showRating)}
          >
            {showRating ? 'Hide' : 'Show'} Metrics
          </button>
        )}
      </div>

      {showRating && rating && (
        <div className="rating-panel">
          <h3>📊 Model Metrics</h3>
          <div className="metrics-grid">
            <div className="metric">
              <span className="metric-label">Net Score</span>
              <span className="metric-value">{rating.net_score.toFixed(2)}</span>
            </div>
            <div className="metric">
              <span className="metric-label">Ramp Up Time</span>
              <span className="metric-value">{rating.ramp_up_time.toFixed(2)}</span>
            </div>
            <div className="metric">
              <span className="metric-label">Bus Factor</span>
              <span className="metric-value">{rating.bus_factor.toFixed(2)}</span>
            </div>
            <div className="metric">
              <span className="metric-label">License</span>
              <span className="metric-value">{rating.license.toFixed(2)}</span>
            </div>
            <div className="metric">
              <span className="metric-label">Code Quality</span>
              <span className="metric-value">{rating.code_quality.toFixed(2)}</span>
            </div>
            <div className="metric">
              <span className="metric-label">Reproducibility</span>
              <span className="metric-value">{rating.reproducibility.toFixed(2)}</span>
            </div>
          </div>
        </div>
      )}

      {nodes.length === 0 ? (
        <div className="empty-graph">
          <p>No lineage data available for this artifact</p>
        </div>
      ) : (
        <div className="flow-wrapper">
          <ReactFlow
            nodes={nodes}
            edges={edges}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            fitView
          >
            <Background color="#aaa" gap={16} />
            <Controls />
            <MiniMap 
              nodeColor="#667eea"
              maskColor="rgba(0, 0, 0, 0.1)"
            />
          </ReactFlow>
        </div>
      )}
    </div>
  );
};

export default LineageGraph;

