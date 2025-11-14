import axios from 'axios'

// In production, nginx proxies /api/* to FastAPI
// For development, use the proxy configured in vite.config.ts
const API_BASE_URL = import.meta.env.VITE_API_URL || '/api'

const client = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
})

// Add auth token to requests if available
client.interceptors.request.use((config) => {
  const token = localStorage.getItem('auth_token')
  if (token) {
    config.headers['X-Authorization'] = `bearer ${token}`
  }
  return config
})

export default client

