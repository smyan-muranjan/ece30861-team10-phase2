import axios from 'axios'

const API_BASE_URL = import.meta.env.VITE_API_URL || ''

const client = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
    'Accept': 'application/json',  // Explicitly request JSON for API calls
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

