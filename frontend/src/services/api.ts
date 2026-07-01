import axios from 'axios'
import type { ChatResponse, UploadOptions, Session } from '../types'

const api = axios.create({
  baseURL: '',
  timeout: 120000,
})

// Documents API
export const documentsApi = {
  async list(params: import('../types').DocumentListParams = {}): Promise<import('../types').DocumentListResponse> {
    const { data } = await api.get('/api/documents/', { params })
    return data
  },

  async get(docId: string): Promise<import('../types').Document> {
    const { data } = await api.get(`/api/documents/${docId}`)
    return data
  },

  async update(docId: string, update: { title?: string; metadata?: Record<string, any> }): Promise<import('../types').Document> {
    const { data } = await api.patch(`/api/documents/${docId}`, update)
    return data
  },

  async upload(file: File, options?: UploadOptions): Promise<{ doc_id: string; chunk_count: number }> {
    const formData = new FormData()
    formData.append('file', file)

    const params: Record<string, string> = {}
    if (options?.parse_method) {
      params.parse_method = options.parse_method
    }
    if (options?.chunk_strategy) {
      params.chunk_strategy = options.chunk_strategy
    }
    if (options?.enrich_metadata !== undefined) {
      params.enrich_metadata = String(options.enrich_metadata)
    }

    const { data } = await api.post('/api/documents/upload', formData, {
      params,
      headers: { 'Content-Type': 'multipart/form-data' },
      timeout: 600000,  // 10 min for large file upload + parsing + graph building
    })
    return data
  },

  async delete(docId: string): Promise<void> {
    await api.delete(`/api/documents/${docId}`)
  },

  downloadUrl(docId: string): string {
    return `/api/documents/${docId}/download`
  },

  async preview(docId: string): Promise<import('../types').DocumentPreview> {
    const { data } = await api.get(`/api/documents/${docId}/preview`)
    return data
  },

  async getStats(docId: string): Promise<import('../types').DocumentStats> {
    const { data } = await api.get(`/api/documents/${docId}/stats`)
    return data
  },

  async reprocess(docId: string, options?: UploadOptions): Promise<{ doc_id: string; chunk_count: number }> {
    const params: Record<string, string> = {}
    if (options?.parse_method) {
      params.parse_method = options.parse_method
    }
    if (options?.chunk_strategy) {
      params.chunk_strategy = options.chunk_strategy
    }
    if (options?.enrich_metadata !== undefined) {
      params.enrich_metadata = String(options.enrich_metadata)
    }
    const { data } = await api.post(`/api/documents/${docId}/reprocess`, null, { params })
    return data
  },

  async getChunks(docId: string): Promise<{ doc_id: string; chunks: any[]; total: number }> {
    const { data } = await api.get(`/api/documents/${docId}/chunks`)
    return data
  },
}

// Chat API
export const chatApi = {
  async send(query: string, topK = 5, sessionId?: string): Promise<ChatResponse> {
    const body: Record<string, any> = { query, top_k: topK }
    if (sessionId) body.session_id = sessionId
    const { data } = await api.post('/api/chat', body)
    return data
  },

  async stream(
    query: string,
    topK: number,
    onToken: (text: string) => void,
    onSources: (sources: any[]) => void,
    onDone: (info: { strategy: string; hallucination_score?: number; session_id?: string }) => void,
    onError: (error: Error) => void,
    sessionId?: string
  ): Promise<void> {
    try {
      const body: Record<string, any> = { query, top_k: topK }
      if (sessionId) body.session_id = sessionId

      const response = await fetch('/api/chat/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      })

      if (!response.ok) {
        throw new Error(`HTTP error ${response.status}`)
      }

      const reader = response.body?.getReader()
      if (!reader) throw new Error('No reader')

      const decoder = new TextDecoder()
      let buffer = ''

      while (true) {
        const { done, value } = await reader.read()
        if (done) break

        buffer += decoder.decode(value, { stream: true })
        const lines = buffer.split('\n')
        buffer = lines.pop() || ''

        for (const line of lines) {
          if (line.startsWith('event: ')) {
            // Skip event lines
            continue
          }
          if (line.startsWith('data: ')) {
            const data = line.slice(6)
            try {
              const parsed = JSON.parse(data)
              // We need to track the event type
              // For simplicity, check the shape of the data
              if (Array.isArray(parsed) && parsed.length > 0 && parsed[0].doc_id) {
                onSources(parsed)
              } else if (parsed.text !== undefined) {
                onToken(parsed.text)
              } else if (parsed.strategy !== undefined) {
                onDone(parsed)
              }
            } catch (e) {
              // Skip invalid JSON
            }
          }
        }
      }
    } catch (error) {
      onError(error as Error)
    }
  },
}

// Sessions API
export const sessionsApi = {
  async list(): Promise<Session[]> {
    const { data } = await api.get('/api/sessions/')
    return data
  },

  async get(sessionId: string): Promise<Session> {
    const { data } = await api.get(`/api/sessions/${sessionId}`)
    return data
  },

  async create(title?: string): Promise<Session> {
    const { data } = await api.post('/api/sessions/', { title: title || '新对话' })
    return data
  },

  async update(sessionId: string, title: string): Promise<void> {
    await api.put(`/api/sessions/${sessionId}`, { title })
  },

  async delete(sessionId: string): Promise<void> {
    await api.delete(`/api/sessions/${sessionId}`)
  },
}

// Health API
export const healthApi = {
  async check(): Promise<boolean> {
    try {
      const { data } = await api.get('/health')
      return data.status === 'ok'
    } catch {
      return false
    }
  },
}
