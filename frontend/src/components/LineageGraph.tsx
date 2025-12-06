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
          height: Math.max(400, 600) // Will be adjusted by layout calculation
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
    const padding = 50

    // Reset positions
    nodeMap.forEach(node => {
      node.level = -1
      node.x = 0
      node.y = 0
    })

    // Find all root nodes (nodes with no parents)
    const allRootNodes = Array.from(nodeMap.values()).filter(node => node.parents.length === 0)
    
    // If no roots, treat all nodes as potential roots (disconnected graph)
    const roots = allRootNodes.length > 0 ? allRootNodes : Array.from(nodeMap.values())

    // BFS to assign levels for each connected component
    const visited = new Set<number>()
    let maxLevel = 0

    roots.forEach(rootNode => {
      if (visited.has(rootNode.id)) return
      
      const queue: { node: GraphNode; level: number }[] = [{ node: rootNode, level: 0 }]

      while (queue.length > 0) {
        const { node, level } = queue.shift()!
        if (visited.has(node.id)) continue
        visited.add(node.id)
        node.level = level
        maxLevel = Math.max(maxLevel, level)

        // Process children
        node.children.forEach(childId => {
          const childNode = nodeMap.get(childId)
          if (childNode && !visited.has(childId)) {
            queue.push({ node: childNode, level: level + 1 })
          }
        })
      }
    })

    // Handle any unvisited nodes (disconnected components)
    nodeMap.forEach(node => {
      if (node.level === -1) {
        node.level = maxLevel + 1
        maxLevel = node.level
      }
    })

    // Group nodes by level
    const nodesByLevel = new Map<number, GraphNode[]>()
    nodeMap.forEach(node => {
      if (!nodesByLevel.has(node.level)) {
        nodesByLevel.set(node.level, [])
      }
      nodesByLevel.get(node.level)!.push(node)
    })

    // Calculate required dimensions based on actual layout
    const maxNodesPerLevel = Math.max(...Array.from(nodesByLevel.values()).map(nodes => nodes.length), 1)
    const minRequiredWidth = maxNodesPerLevel * horizontalSpacing + padding * 2
    const requiredWidth = Math.max(dimensions.width, minRequiredWidth)
    const requiredHeight = Math.max(400, (maxLevel + 1) * verticalSpacing + padding * 2)

    // Position nodes
    nodesByLevel.forEach((nodes, level) => {
      const y = padding + level * verticalSpacing
      const totalWidth = nodes.length * horizontalSpacing
      const startX = padding + (requiredWidth - totalWidth) / 2 + nodeWidth / 2

      nodes.forEach((node, index) => {
        node.x = startX + index * horizontalSpacing
        node.y = y
      })
    })

    // Update dimensions to fit all nodes
    return { width: requiredWidth, height: requiredHeight }
  }

  const layoutDimensions = calculateLayout()
  // Use layout dimensions to ensure all nodes are visible
  const actualWidth = layoutDimensions.width
  const actualHeight = layoutDimensions.height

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
            width={actualWidth}
            height={actualHeight}
            className="lineage-svg"
            viewBox={`0 0 ${actualWidth} ${actualHeight}`}
            preserveAspectRatio="xMidYMid meet"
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
              <filter id="glow">
                <feGaussianBlur stdDeviation="4" result="coloredBlur"/>
                <feMerge>
                  <feMergeNode in="coloredBlur"/>
                  <feMergeNode in="SourceGraphic"/>
                </feMerge>
              </filter>
            </defs>

            {/* Draw edges first (so they appear behind nodes) */}
            {edges.map((edge, index) => {
              const fromNode = nodeMap.get(edge.from)
              const toNode = nodeMap.get(edge.to)
              if (!fromNode || !toNode) return null

              const dx = toNode.x - fromNode.x
              const dy = toNode.y - fromNode.y
              const distance = Math.sqrt(dx * dx + dy * dy)
              const angle = Math.atan2(dy, dx)
              const nodeRadius = 40

              // Calculate edge start/end points (on node circumference)
              const startX = fromNode.x + Math.cos(angle) * nodeRadius
              const startY = fromNode.y + Math.sin(angle) * nodeRadius
              const endX = toNode.x - Math.cos(angle) * nodeRadius
              const endY = toNode.y - Math.sin(angle) * nodeRadius

              // Find edges that share the same from/to nodes to offset labels
              const parallelEdges = edges.filter(e => {
                const eFrom = nodeMap.get(e.from)
                const eTo = nodeMap.get(e.to)
                if (!eFrom || !eTo) return false
                // Check if edges are roughly parallel (same direction)
                const eDx = eTo.x - eFrom.x
                const eDy = eTo.y - eFrom.y
                const eAngle = Math.atan2(eDy, eDx)
                const angleDiff = Math.abs(angle - eAngle)
                return angleDiff < 0.3 || angleDiff > Math.PI - 0.3
              })
              const parallelIndex = parallelEdges.findIndex(e => e === edge)

              // Control points for curved edge - offset based on parallel edges
              const curveOffset = -30 - (parallelIndex * 15) // Offset each parallel edge
              const t = 0.5 // Position along curve (0 to 1)
              const midX = startX + (endX - startX) * t
              const midY = startY + (endY - startY) * t + curveOffset

              // Calculate perpendicular offset for label to avoid overlap
              const perpAngle = angle + Math.PI / 2
              const labelOffsetX = Math.cos(perpAngle) * (parallelIndex * 8)
              const labelOffsetY = Math.sin(perpAngle) * (parallelIndex * 8)
              const labelX = midX + labelOffsetX
              const labelY = midY - 8 + labelOffsetY

              // Format relationship name for display
              const formatRelationship = (rel: string): string => {
                // Convert snake_case to Title Case
                return rel
                  .split('_')
                  .map(word => word.charAt(0).toUpperCase() + word.slice(1))
                  .join(' ')
              }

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
                  {/* Label background for readability */}
                  <rect
                    x={labelX - 35}
                    y={labelY - 8}
                    width={70}
                    height={14}
                    fill="var(--color-bg-primary)"
                    fillOpacity="0.9"
                    rx="3"
                    className="graph-edge-label-bg"
                  />
                  <text
                    x={labelX}
                    y={labelY}
                    textAnchor="middle"
                    fontSize="10"
                    fill="var(--color-text-secondary)"
                    className="graph-edge-label"
                    pointerEvents="none"
                  >
                    {formatRelationship(edge.relationship)}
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
                  style={{ cursor: 'pointer', transformOrigin: 'center' }}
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
                    filter={isHovered ? "url(#shadow) url(#glow)" : "url(#shadow)"}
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


