import axios from 'axios'
import type { GraphSearchResult, GraphOverview, GraphNeighborResult } from '../types/graph'

const api = axios.create({ baseURL: '', timeout: 30000 })

export const graphApi = {
  async explore(limit = 80): Promise<GraphSearchResult> {
    const { data } = await api.get('/api/graph/explore', { params: { limit } })
    return data
  },

  async search(q: string, limit = 50): Promise<GraphSearchResult> {
    const { data } = await api.get('/api/graph/search', { params: { q, limit } })
    return data
  },

  async getEntity(name: string): Promise<GraphNeighborResult> {
    const { data } = await api.get(`/api/graph/entities/${encodeURIComponent(name)}`)
    return data
  },

  async getNeighbors(entity: string, hops = 1): Promise<GraphNeighborResult> {
    const { data } = await api.get('/api/graph/neighbors', { params: { entity, hops } })
    return data
  },

  async getCommunity(id: number): Promise<any> {
    const { data } = await api.get(`/api/graph/community/${id}`)
    return data
  },

  async getOverview(): Promise<GraphOverview> {
    const { data } = await api.get('/api/graph/overview')
    return data
  },

  async getDocGraph(docId: string): Promise<GraphSearchResult> {
    const { data } = await api.get(`/api/graph/doc/${docId}`)
    return data
  },

  async fuseEntities(): Promise<{ status: string; merged: number; pairs_checked: number }> {
    const { data } = await api.post('/api/graph/fuse-entities')
    return data
  },
}
