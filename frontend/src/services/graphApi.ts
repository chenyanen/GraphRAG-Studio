import { api } from './api'
import type { GraphSearchResult, GraphOverview, GraphNeighborResult, Community, CommunityDetail } from '../types/graph'

export const graphApi = {
  async explore(kbId: string, limit = 80): Promise<GraphSearchResult> {
    const { data } = await api.get('/api/graph/explore', { params: { kb_id: kbId, limit } })
    return data
  },

  async search(kbId: string, q: string, limit = 50): Promise<GraphSearchResult> {
    const { data } = await api.get('/api/graph/search', { params: { kb_id: kbId, q, limit } })
    return data
  },

  async getEntity(kbId: string, name: string): Promise<GraphNeighborResult> {
    const { data } = await api.get(`/api/graph/entities/${encodeURIComponent(name)}`, { params: { kb_id: kbId } })
    return data
  },

  async getNeighbors(kbId: string, entity: string, hops = 1): Promise<GraphNeighborResult> {
    const { data } = await api.get('/api/graph/neighbors', { params: { kb_id: kbId, entity, hops } })
    return data
  },

  async getAllCommunities(kbId: string): Promise<Community[]> {
    const { data } = await api.get('/api/graph/communities', { params: { kb_id: kbId } })
    return data
  },

  async getCommunity(kbId: string, id: number): Promise<CommunityDetail> {
    const { data } = await api.get(`/api/graph/community/${id}`, { params: { kb_id: kbId } })
    return data
  },

  async getCommunitySubgraph(kbId: string, id: number, limit = 100): Promise<GraphSearchResult> {
    const { data } = await api.get(`/api/graph/community/${id}/subgraph`, { params: { kb_id: kbId, limit } })
    return data
  },

  async getOverview(kbId: string): Promise<GraphOverview> {
    const { data } = await api.get('/api/graph/overview', { params: { kb_id: kbId } })
    return data
  },

  async getDocGraph(kbId: string, docId: string): Promise<GraphSearchResult> {
    const { data } = await api.get(`/api/graph/doc/${docId}`, { params: { kb_id: kbId } })
    return data
  },

  async fuseEntities(kbId: string): Promise<{ status: string; merged: number; pairs_checked: number }> {
    const { data } = await api.post('/api/graph/fuse-entities', null, { params: { kb_id: kbId } })
    return data
  },
}
