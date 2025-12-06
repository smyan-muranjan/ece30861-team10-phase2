import { useState, useEffect, useRef } from 'react'
import { ArtifactLineageGraph } from '../api/artifacts'
import './LineageGraph.css'

interface LineageGraphProps {
  graph: ArtifactLineageGraph
}

interface GraphNode {
  id: number
  name: string
  source: string
  x: number
  y: number
  level: number
  children: number[]
  parents: number[]
}

interface GraphEdge {
  from: number
  to: number
  relationship: string
}

export default function LineageGraph({ graph }: LineageGraphProps) {
  const svgRef = useRef<SVGSVGElement>(null)
  const [dimensions, setDimensions] = useState({ width: 800, height: 600 })
  const [hoveredNode, setHoveredNode] = useState<number | null>(null)

  useEffect(() => {
    const updateDimensions = () => {
      if (svgRef.current?.parentElement) {
        const parentWidth = svgRef.current.parentElement.clientWidth
        setDimensions({
          width: Math.max(800, parentWidth - 40),
          height: Math.max(400, Math.min(600, graph.nodes.length * 100 + 200))
        })
      }
    }
    updateDimensions()
    window.addEventListener('resize', updateDimensions)
    return () => window.removeEventListener('resize', updateDimensions)
  }, [graph.nodes.length])

  if (graph.nodes.length === 0) {
    return <p>No lineage data available.</p>
  }

  const treescore = graph.treescore ?? null
  const hasTreescore = treescore !== null && treescore !== undefined

  // Build graph structure
  const nodeMap = new Map<number, GraphNode>()
  const edges: GraphEdge[] = []

  // Initialize nodes
  graph.nodes.forEach(node => {
    nodeMap.set(node.artifact_id, {
      id: node.artifact_id,
      name: node.name,
      source: node.source,
      x: 0,
      y: 0,
      level: 0,
      children: [],
      parents: []
    })
  })

  // Process edges to build relationships
  graph.edges.forEach(edge => {
    edges.push({
      from: edge.from_node_artifact_id,
      to: edge.to_node_artifact_id,
      relationship: edge.relationship
    })

    const fromNode = nodeMap.get(edge.from_node_artifact_id)
    const toNode = nodeMap.get(edge.to_node_artifact_id)

    if (fromNode && toNode) {
      fromNode.children.push(edge.to_node_artifact_id)
      toNode.parents.push(edge.from_node_artifact_id)
    }
  })

  // Find root nodes (nodes with no parents) - these are the base models
  const rootNodes = Array.from(nodeMap.values()).filter(node => node.parents.length === 0)

  // If no root found, use the first node or a node with the most children
  const rootNode = rootNodes.length > 0 
    ? rootNodes[0] 
    : Array.from(nodeMap.values())[0]

  // Calculate hierarchical layout (tree layout)
  const calculateLayout = () => {
    const nodeWidth = 180
    const horizontalSpacing = 250
    const verticalSpacing = 150
    const startY = 50

    // Reset positions
    nodeMap.forEach(node => {
      node.level = -1
      node.x = 0
      node.y = 0
    })

    // BFS to assign levels
    const queue: { node: GraphNode; level: number }[] = [{ node: rootNode, level: 0 }]
    const visited = new Set<number>()

    while (queue.length > 0) {
      const { node, level } = queue.shift()!
      if (visited.has(node.id)) continue
      visited.add(node.id)
      node.level = level

      // Process children
      node.children.forEach(childId => {
        const childNode = nodeMap.get(childId)
        if (childNode && !visited.has(childId)) {
          queue.push({ node: childNode, level: level + 1 })
        }
      })
    }

    // Group nodes by level
    const nodesByLevel = new Map<number, GraphNode[]>()
    nodeMap.forEach(node => {
      if (node.level >= 0) {
        if (!nodesByLevel.has(node.level)) {
          nodesByLevel.set(node.level, [])
        }
        nodesByLevel.get(node.level)!.push(node)
      }
    })

    // Position nodes
    nodesByLevel.forEach((nodes, level) => {
      const y = startY + level * verticalSpacing
      const totalWidth = nodes.length * horizontalSpacing
      const startXForLevel = (dimensions.width - totalWidth) / 2 + nodeWidth / 2

      nodes.forEach((node, index) => {
        node.x = startXForLevel + index * horizontalSpacing
        node.y = y
      })
    })
  }

  calculateLayout()

  const nodes = Array.from(nodeMap.values())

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

      <div className="lineage-visual-container">
        <h3>Lineage Graph Visualization</h3>
        <div className="graph-svg-container">
          <svg
            ref={svgRef}
            width={dimensions.width}
            height={dimensions.height}
            className="lineage-svg"
            viewBox={`0 0 ${dimensions.width} ${dimensions.height}`}
          >
            <defs>
              <marker
                id="arrowhead"
                markerWidth="10"
                markerHeight="10"
                refX="9"
                refY="3"
                orient="auto"
              >
                <polygon points="0 0, 10 3, 0 6" fill="var(--color-accent)" />
              </marker>
              <filter id="shadow">
                <feDropShadow dx="2" dy="2" stdDeviation="3" floodOpacity="0.3" />
              </filter>
            </defs>

            {/* Draw edges first (so they appear behind nodes) */}
            {edges.map((edge, index) => {
              const fromNode = nodeMap.get(edge.from)
              const toNode = nodeMap.get(edge.to)
              if (!fromNode || !toNode) return null

              const dx = toNode.x - fromNode.x
              const dy = toNode.y - fromNode.y
              const angle = Math.atan2(dy, dx)
              const nodeRadius = 40

              // Calculate edge start/end points (on node circumference)
              const startX = fromNode.x + Math.cos(angle) * nodeRadius
              const startY = fromNode.y + Math.sin(angle) * nodeRadius
              const endX = toNode.x - Math.cos(angle) * nodeRadius
              const endY = toNode.y - Math.sin(angle) * nodeRadius

              // Control points for curved edge
              const midX = (startX + endX) / 2
              const midY = (startY + endY) / 2 - 20

              return (
                <g key={`edge-${index}`}>
                  <path
                    d={`M ${startX} ${startY} Q ${midX} ${midY} ${endX} ${endY}`}
                    stroke="var(--color-accent)"
                    strokeWidth="2"
                    fill="none"
                    markerEnd="url(#arrowhead)"
                    opacity={hoveredNode === edge.from || hoveredNode === edge.to ? 1 : 0.5}
                    className="graph-edge-line"
                  />
                  <text
                    x={midX}
                    y={midY - 5}
                    textAnchor="middle"
                    fontSize="10"
                    fill="var(--color-text-secondary)"
                    className="graph-edge-label"
                  >
                    {edge.relationship}
                  </text>
                </g>
              )
            })}

            {/* Draw nodes */}
            {nodes.map(node => {
              const isHovered = hoveredNode === node.id
              return (
                <g
                  key={`node-${node.id}`}
                  transform={`translate(${node.x}, ${node.y})`}
                  onMouseEnter={() => setHoveredNode(node.id)}
                  onMouseLeave={() => setHoveredNode(null)}
                  className="graph-node-group"
                  style={{ cursor: 'pointer' }}
                >
                  {/* Node circle/rectangle */}
                  <rect
                    x="-60"
                    y="-30"
                    width="120"
                    height="60"
                    rx="8"
                    ry="8"
                    fill={isHovered ? "var(--color-accent)" : "var(--color-bg-primary)"}
                    stroke={isHovered ? "var(--color-accent-hover)" : "var(--color-accent)"}
                    strokeWidth={isHovered ? "3" : "2"}
                    filter="url(#shadow)"
                    className="graph-node-shape"
                  />
                  {/* Node label */}
                  <text
                    x="0"
                    y="-5"
                    textAnchor="middle"
                    fontSize="12"
                    fontWeight="600"
                    fill={isHovered ? "white" : "var(--color-text-primary)"}
                    className="graph-node-name"
                  >
                    {node.name.length > 15 ? node.name.substring(0, 15) + '...' : node.name}
                  </text>
                  {/* Node ID */}
                  <text
                    x="0"
                    y="12"
                    textAnchor="middle"
                    fontSize="10"
                    fill={isHovered ? "rgba(255,255,255,0.9)" : "var(--color-text-muted)"}
                    className="graph-node-id"
                  >
                    ID: {node.id}
                  </text>
                </g>
              )
            })}
          </svg>
        </div>

        {/* Legend */}
        <div className="graph-legend">
          <div className="legend-item">
            <div className="legend-color" style={{ backgroundColor: 'var(--color-accent)' }}></div>
            <span>Artifact Node</span>
          </div>
          <div className="legend-item">
            <svg width="40" height="20">
              <path d="M 5 10 Q 20 0 35 10" stroke="var(--color-accent)" strokeWidth="2" fill="none" markerEnd="url(#arrowhead)" />
            </svg>
            <span>Relationship</span>
          </div>
        </div>
      </div>

      {/* Collapsible details section */}
      <details className="lineage-details">
        <summary>View Details ({graph.nodes.length} nodes, {graph.edges.length} relationships)</summary>
        <div className="lineage-nodes">
          <h4>Nodes</h4>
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
          <h4>Relationships</h4>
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
      </details>
    </div>
  )
}


