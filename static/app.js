/*
  PLACEHOLDER FRONTEND JS - NOT PRODUCTION READY
  
  This JavaScript file makes API calls to placeholder Flask endpoints.
  When deploying to AWS, change:
  
  1. Replace fetch() URLs to point to API Gateway endpoints
  2. Add AWS authentication headers (Cognito tokens)
  3. Handle pre-signed URLs from S3 for downloads
  4. Update error handling for API Gateway responses
  5. Configure CORS properly for cross-origin requests
  
  EXAMPLE CHANGE:
  FROM: fetch('/api/upload', ...)
  TO:   fetch('https://abc123.execute-api.us-east-1.amazonaws.com/prod/upload', ...)
*/

// Wait for DOM to load
document.addEventListener('DOMContentLoaded', () => {
    initializeHealthDashboard();
    initializeUploadForm();
    initializeIngestForm();
    initializeBrowseSection();
    initializeSearchSection();
});

// Initialize health dashboard
function initializeHealthDashboard() {
    const triggerBtn = document.getElementById('trigger-performance-test');
    const reqPerSecEl = document.getElementById('req-per-sec');
    const errorRateEl = document.getElementById('error-rate');
    const avgLatencyEl = document.getElementById('avg-latency');
    const activeDownloadsEl = document.getElementById('active-downloads');

    // Load initial health data
    loadHealthData();

    // Update health data every 30 seconds
    setInterval(loadHealthData, 30000);

    // Trigger performance test
    if (triggerBtn) {
        triggerBtn.addEventListener('click', async () => {
            triggerBtn.disabled = true;
            triggerBtn.textContent = 'Running test...';
            
            try {
                // Simulate performance test trigger (placeholder)
                await new Promise(resolve => setTimeout(resolve, 2000));
                showNotification('Performance test triggered successfully', 'success');
            } catch (error) {
                showNotification('Failed to start performance test: ' + error.message, 'error');
            } finally {
                triggerBtn.disabled = false;
                triggerBtn.textContent = 'Run Performance Test';
            }
        });
    }

    async function loadHealthData() {
        try {
            const response = await fetch('/api/health');
            const health = await response.json();
            
            if (reqPerSecEl) reqPerSecEl.textContent = health.requests_per_sec?.toFixed(2) || '--';
            if (errorRateEl) errorRateEl.textContent = (health.error_rate * 100).toFixed(2) + '%' || '--';
            if (avgLatencyEl) avgLatencyEl.textContent = health.avg_latency_ms?.toFixed(1) || '--';
            if (activeDownloadsEl) activeDownloadsEl.textContent = health.active_downloads || '--';
        } catch (error) {
            console.error('Failed to load health data:', error);
        }
    }
}

// Initialize upload form
function initializeUploadForm() {
    const form = document.getElementById('upload-form');
    const statusEl = document.getElementById('upload-status');
    
    if (form) {
        form.addEventListener('submit', async (e) => {
            e.preventDefault();
            
            const fileInput = document.getElementById('model-file');
            const file = fileInput.files[0];
            
            if (!file) {
                showStatus('Please select a file', 'error', statusEl);
                return;
            }
            
            showStatus('Uploading model...', 'info', statusEl);
            
            try {
                const formData = new FormData();
                formData.append('model', file);
                
                const response = await fetch('/api/upload', {
                    method: 'POST',
                    body: formData
                });
                
                if (!response.ok) {
                    throw new Error(`HTTP error! status: ${response.status}`);
                }
                
                const result = await response.json();
                showStatus(`Upload successful! Model ID: ${result.model_id}`, 'success', statusEl);
                form.reset();
            } catch (error) {
                showStatus('Upload failed: ' + error.message, 'error', statusEl);
            }
        });
    }
}

// Initialize ingest form
function initializeIngestForm() {
    const form = document.getElementById('ingest-form');
    const statusEl = document.getElementById('ingest-status');
    
    if (form) {
        form.addEventListener('submit', async (e) => {
            e.preventDefault();
            
            const hfModelIdInput = document.getElementById('hf-model-id');
            const hfModelId = hfModelIdInput.value.trim();
            
            if (!hfModelId) {
                showStatus('Please enter a Hugging Face model ID', 'error', statusEl);
                return;
            }
            
            showStatus('Ingesting model...', 'info', statusEl);
            
            try {
                const response = await fetch(`/api/ingest/${hfModelId}`, {
                    method: 'POST'
                });
                
                const result = await response.json();
                
                if (result.status === 'rejected') {
                    showStatus(`Ingest rejected: ${result.reason} (score: ${result.score})`, 'error', statusEl);
                } else {
                    showStatus(`Successfully ingested ${hfModelId}! Model ID: ${result.model_id}`, 'success', statusEl);
                }
                
                hfModelIdInput.value = '';
            } catch (error) {
                showStatus('Ingest failed: ' + error.message, 'error', statusEl);
            }
        });
    }
}

// Initialize browse section
function initializeBrowseSection() {
    const loadBtn = document.getElementById('load-models-btn');
    
    if (loadBtn) {
        loadBtn.addEventListener('click', loadModels);
    }
    
    async function loadModels() {
        const limit = document.getElementById('limit')?.value || 25;
        const modelsListEl = document.getElementById('models-list');
        
        if (modelsListEl) {
            modelsListEl.innerHTML = '<div class="loading">Loading models...</div>';
        }
        
        try {
            const response = await fetch(`/api/packages?limit=${limit}&offset=0`);
            const data = await response.json();
            displayModels(data.packages);
        } catch (error) {
            if (modelsListEl) {
                modelsListEl.innerHTML = `<div class="status-error">Failed to load models: ${error.message}</div>`;
            }
        }
    }
    
    function displayModels(packages) {
        const modelsListEl = document.getElementById('models-list');
        
        if (!modelsListEl) return;
        
        if (!packages || packages.length === 0) {
            modelsListEl.innerHTML = '<p>No models found.</p>';
            return;
        }
        
        modelsListEl.innerHTML = packages.map(model => `
            <div class="model-card">
                <h3>${model.name || 'Unknown'}</h3>
                <p><strong>ID:</strong> ${model.id}</p>
                <p><strong>Net Score:</strong> ${(model.net_score || 0).toFixed(2)}</p>
                <p><strong>License:</strong> ${model.license || 'N/A'}</p>
                <p><strong>Size:</strong> ${formatBytes(model.size_bytes || 0)}</p>
                <button class="btn btn-secondary" onclick="viewModel('${model.id}')">View Details</button>
                <button class="btn btn-primary" onclick="downloadModel('${model.id}')">Download</button>
            </div>
        `).join('');
    }
}

// Initialize search section
function initializeSearchSection() {
    const form = document.getElementById('search-form');
    const resultsEl = document.getElementById('search-results');
    
    if (form) {
        form.addEventListener('submit', async (e) => {
            e.preventDefault();
            
            const queryInput = document.getElementById('search-query');
            const query = queryInput.value.trim();
            
            if (!query) {
                return;
            }
            
            if (resultsEl) {
                resultsEl.innerHTML = '<div class="loading">Searching...</div>';
            }
            
            try {
                const response = await fetch(`/api/search?q=${encodeURIComponent(query)}`);
                const data = await response.json();
                displaySearchResults(data.results);
            } catch (error) {
                if (resultsEl) {
                    resultsEl.innerHTML = `<div class="status-error">Search failed: ${error.message}</div>`;
                }
            }
        });
    }
    
    function displaySearchResults(results) {
        const resultsEl = document.getElementById('search-results');
        
        if (!resultsEl) return;
        
        if (!results || results.length === 0) {
            resultsEl.innerHTML = '<p>No results found.</p>';
            return;
        }

        resultsEl.innerHTML = results.map(model => `
            <div class="model-card">
                <h3>${model.name || 'Unknown'}</h3>
                <p><strong>ID:</strong> ${model.id}</p>
                <p><strong>Net Score:</strong> ${(model.net_score || 0).toFixed(2)}</p>
                <p><strong>License:</strong> ${model.license || 'N/A'}</p>
                <button class="btn btn-secondary" onclick="viewModel('${model.id}')">View Details</button>
            </div>
        `).join('');
    }
}

// Helper functions
function showStatus(message, type, element) {
    element.textContent = message;
    element.className = `status-${type}`;
    element.style.display = 'block';
}

function showNotification(message, type) {
    // Simple alert for now - can be enhanced with a toast notification
    alert(message);
}

function formatBytes(bytes) {
    if (bytes === 0) return '0 Bytes';
    const k = 1024;
    const sizes = ['Bytes', 'KB', 'MB', 'GB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return Math.round(bytes / Math.pow(k, i) * 100) / 100 + ' ' + sizes[i];
}

// change implementation based on API
function viewModel(modelId) {
    fetch(`/api/packages/${modelId}`)
        .then(response => response.json())
        .then(model => {
            alert(`Model Details:\n\n` +
                  `Name: ${model.name}\n` +
                  `ID: ${model.id}\n` +
                  `Net Score: ${model.net_score}\n` +
                  `License: ${model.license}\n` +
                  `Size: ${formatBytes(model.size_bytes)}\n` +
                  `Upload Date: ${model.upload_date}`);
        })
        .catch(error => {
            alert('Failed to load model details: ' + error.message);
        });
}

// change implementation based on API
function downloadModel(modelId) {
    fetch(`/api/packages/${modelId}/download`)
        .then(response => response.json())
        .then(data => {
            alert(`Download URL: ${data.download_url}\n\n${data.message}`);
        })
        .catch(error => {
            alert('Download failed: ' + error.message);
        });
}

