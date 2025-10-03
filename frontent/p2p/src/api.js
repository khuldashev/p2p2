import axios from 'axios'

const BASE_URL = import.meta.env.VITE_API_URL || '/api/'

export function api(token) {
  return axios.create({
    baseURL: BASE_URL,
    headers: { Authorization: `Bearer ${token}` }
  })
}