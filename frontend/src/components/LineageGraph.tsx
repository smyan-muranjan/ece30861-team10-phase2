import { ArtifactLineageGraph } from '../api/artifacts'
import './LineageGraph.css'

interface LineageGraphProps {
  graph: ArtifactLineageGraph
}

export default function LineageGraph({ graph }: LineageGraphProps) {
  if (graph.nodes.length === 0) {
    return <p>No lineage data available.</p>
  }

  const treescore = graph.treescore ?? null
  const hasTreescore = treescore !== null && treescore !== undefined

  return (
    <div className="lineage-graph" role="img" aria-label="Lineage graph visualization">
      {hasTreescore && (
        <div className="lineage-treescore">
          <h3>Treescore</h3>
          <div className="treescore-value" aria-label={`Treescore: ${treescore.toFixed(3)}`}>
            <span className="treescore-number">{treescore.toFixed(3)}</span>
            <span className="treescore-description">
              {graph.edges.length === 0
                ? 'Base model (no parent models)'
                : `Average NetScore of ${graph.edges.filter(e => e.relationship === 'parent_model').length} parent model(s)`}
            </span>
          </div>
        </div>
      )}
      <div className="lineage-nodes">
        <h3>Nodes ({graph.nodes.length})</h3>
        <ul className="node-list" role="list">
          {graph.nodes.map((node) => (
            <li key={node.artifact_id} className="node-item">
              <span className="node-id">{node.artifact_id}</span>
              <span className="node-name">{node.name}</span>
              <span className="node-source">Source: {node.source}</span>
            </li>
          ))}
        </ul>
      </div>

      <div className="lineage-edges">
        <h3>Relationships ({graph.edges.length})</h3>
        {graph.edges.length > 0 ? (
          <ul className="edge-list" role="list">
            {graph.edges.map((edge, index) => (
              <li key={index} className="edge-item">
                <span className="edge-from">{edge.from_node_artifact_id}</span>
                <span className="edge-relationship">{edge.relationship}</span>
                <span className="edge-to">{edge.to_node_artifact_id}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p>No relationships defined.</p>
        )}
      </div>

      {/* Simple visual representation */}
      <div className="lineage-visual">
        <h3>Visual Graph</h3>
        <div className="graph-container">
          {graph.nodes.map((node) => (
            <div key={node.artifact_id} className="graph-node" id={`node-${node.artifact_id}`}>
              <div className="graph-node-label">{node.name}</div>
              <div className="graph-node-id">ID: {node.artifact_id}</div>
            </div>
          ))}
        </div>
        {graph.edges.length > 0 && (
          <div className="graph-relationships" aria-hidden="true">
            {graph.edges.map((edge, index) => (
              <div key={index} className="graph-edge">
                <span className="graph-edge-label">{edge.relationship}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}


