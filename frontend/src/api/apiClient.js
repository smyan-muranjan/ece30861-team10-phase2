import axios from 'axios';

// API Base URL - configure this based on environment
const API_BASE_URL = process.env.REACT_APP_API_URL || 'https://your-api-gateway-url.amazonaws.com/Prod';

// Create axios instance with default config
const apiClient = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
  timeout: 30000, // 30 second timeout
});

// Request interceptor for adding auth token if needed
apiClient.interceptors.request.use(
  (config) => {
    // Add X-Authorization header if token exists
    const token = localStorage.getItem('authToken');
    if (token) {
      config.headers['X-Authorization'] = token;
    }
    return config;
  },
  (error) => {
    return Promise.reject(error);
  }
);

// Response interceptor for error handling
apiClient.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response) {
      // Server responded with error status
      console.error('API Error:', error.response.status, error.response.data);
    } else if (error.request) {
      // Request made but no response received
      console.error('Network Error:', error.message);
    } else {
      // Something else happened
      console.error('Error:', error.message);
    }
    return Promise.reject(error);
  }
);

// API Methods
export const uploadArtifact = async (artifactType, url) => {
  try {
    const response = await apiClient.post(`/artifact/${artifactType}`, {
      url: url
    });
    return response.data;
  } catch (error) {
    throw error;
  }
};

export const getArtifactLineage = async (artifactId) => {
  try {
    const response = await apiClient.get(`/artifact/model/${artifactId}/lineage`);
    return response.data;
  } catch (error) {
    throw error;
  }
};

export const getArtifactRating = async (artifactId) => {
  try {
    const response = await apiClient.get(`/artifact/model/${artifactId}/rate`);
    return response.data;
  } catch (error) {
    throw error;
  }
};

export const getArtifact = async (artifactType, artifactId) => {
  try {
    const response = await apiClient.get(`/artifacts/${artifactType}/${artifactId}`);
    return response.data;
  } catch (error) {
    throw error;
  }
};

export const searchArtifacts = async (queries, offset = null) => {
  try {
    const params = offset ? { offset } : {};
    const response = await apiClient.post('/artifacts', queries, { params });
    return response.data;
  } catch (error) {
    throw error;
  }
};

export const getArtifactsByName = async (name) => {
  try {
    const response = await apiClient.get(`/artifact/byName/${name}`);
    return response.data;
  } catch (error) {
    throw error;
  }
};

export const searchByRegex = async (regex) => {
  try {
    const response = await apiClient.post('/artifact/byRegEx', { regex });
    return response.data;
  } catch (error) {
    throw error;
  }
};

export const getTracks = async () => {
  try {
    const response = await apiClient.get('/tracks');
    return response.data;
  } catch (error) {
    throw error;
  }
};

export default apiClient;

