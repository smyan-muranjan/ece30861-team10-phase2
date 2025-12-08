/**
 * Test Data Generator for Lineage Graph Visualization
 * 
 * Use these functions to generate sample lineage graphs for testing
 * without needing a backend connection.
 */

import { ArtifactLineageGraph } from '../api/artifacts'

/**
 * Generate a simple test lineage graph (2 nodes, 1 edge)
 */
export function generateSimpleLineageGraph(): ArtifactLineageGraph {
  return {
    nodes: [
      { artifact_id: 1, name: 'bert-base-uncased', source: 'config_json' },
      { artifact_id: 2, name: 'my-fine-tuned-model', source: 'config_json' },
    ],
    edges: [
      { from_node_artifact_id: 1, to_node_artifact_id: 2, relationship: 'base_model' },
    ],
    treescore: 0.75
  }
}

/**
 * Generate a medium complexity test lineage graph (4 nodes, 3 edges)
 */
export function generateTestLineageGraph(): ArtifactLineageGraph {
  return {
    nodes: [
      { artifact_id: 1, name: 'bert-base-uncased', source: 'config_json' },
      { artifact_id: 2, name: 'bert-large-uncased', source: 'config_json' },
      { artifact_id: 3, name: 'my-fine-tuned-model', source: 'config_json' },
      { artifact_id: 4, name: 'training-dataset', source: 'readme' },
    ],
    edges: [
      { from_node_artifact_id: 1, to_node_artifact_id: 3, relationship: 'base_model' },
      { from_node_artifact_id: 4, to_node_artifact_id: 3, relationship: 'fine_tuning_dataset' },
      { from_node_artifact_id: 2, to_node_artifact_id: 1, relationship: 'parent_model' },
    ],
    treescore: 0.85
  }
}

/**
 * Generate a complex lineage graph (6 nodes, 5 edges)
 */
export function generateComplexLineageGraph(): ArtifactLineageGraph {
  return {
    nodes: [
      { artifact_id: 1, name: 'gpt-2', source: 'config_json' },
      { artifact_id: 2, name: 'gpt-2-medium', source: 'config_json' },
      { artifact_id: 3, name: 'gpt-2-large', source: 'config_json' },
      { artifact_id: 4, name: 'my-chatbot', source: 'config_json' },
      { artifact_id: 5, name: 'conversation-dataset', source: 'readme' },
      { artifact_id: 6, name: 'instruction-dataset', source: 'readme' },
    ],
    edges: [
      { from_node_artifact_id: 1, to_node_artifact_id: 2, relationship: 'parent_model' },
      { from_node_artifact_id: 2, to_node_artifact_id: 3, relationship: 'parent_model' },
      { from_node_artifact_id: 3, to_node_artifact_id: 4, relationship: 'base_model' },
      { from_node_artifact_id: 5, to_node_artifact_id: 4, relationship: 'fine_tuning_dataset' },
      { from_node_artifact_id: 6, to_node_artifact_id: 4, relationship: 'fine_tuning_dataset' },
    ],
    treescore: 0.92
  }
}

/**
 * Generate an empty lineage graph (1 node, no edges)
 */
export function generateEmptyLineageGraph(): ArtifactLineageGraph {
  return {
    nodes: [
      { artifact_id: 1, name: 'standalone-model', source: 'config_json' },
    ],
    edges: [],
    treescore: null
  }
}

/**
 * Generate a very large lineage graph (10+ nodes) for stress testing
 */
export function generateLargeLineageGraph(): ArtifactLineageGraph {
  const nodes = []
  const edges = []
  
  // Create base models
  for (let i = 1; i <= 3; i++) {
    nodes.push({
      artifact_id: i,
      name: `base-model-${i}`,
      source: 'config_json'
    })
  }
  
  // Create intermediate models
  for (let i = 4; i <= 7; i++) {
    nodes.push({
      artifact_id: i,
      name: `intermediate-model-${i - 3}`,
      source: 'config_json'
    })
    // Connect to base models
    edges.push({
      from_node_artifact_id: (i - 3),
      to_node_artifact_id: i,
      relationship: 'base_model'
    })
  }
  
  // Create final models
  for (let i = 8; i <= 10; i++) {
    nodes.push({
      artifact_id: i,
      name: `final-model-${i - 7}`,
      source: 'config_json'
    })
    // Connect to intermediate models
    edges.push({
      from_node_artifact_id: (i - 4),
      to_node_artifact_id: i,
      relationship: 'base_model'
    })
  }
  
  // Add datasets
  for (let i = 11; i <= 13; i++) {
    nodes.push({
      artifact_id: i,
      name: `dataset-${i - 10}`,
      source: 'readme'
    })
    // Connect datasets to final models
    edges.push({
      from_node_artifact_id: i,
      to_node_artifact_id: (i - 3),
      relationship: 'fine_tuning_dataset'
    })
  }
  
  return {
    nodes,
    edges,
    treescore: 0.88
  }
}

/**
 * Generate a graph with a very long node name (for testing truncation)
 */
export function generateLongNameLineageGraph(): ArtifactLineageGraph {
  return {
    nodes: [
      { 
        artifact_id: 1, 
        name: 'this-is-a-very-long-model-name-that-should-be-truncated-in-the-visualization', 
        source: 'config_json' 
      },
      { artifact_id: 2, name: 'short-name', source: 'config_json' },
    ],
    edges: [
      { from_node_artifact_id: 1, to_node_artifact_id: 2, relationship: 'base_model' },
    ],
    treescore: 0.80
  }
}


