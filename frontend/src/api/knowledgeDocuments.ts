import { apiMode, requestJson } from './client'

export interface IndexedKnowledgeDocument {
  documentId: string
  title: string
  documentType: string
  jurisdictionId: string
  version: string
  sourceUrl: string | null
  effectiveFrom: string | null
  effectiveTo: string | null
  indexedChunkCount: number
  indexedAt: string
}

interface IndexedKnowledgeDocumentDTO {
  document_id: string
  title: string
  document_type: string
  jurisdiction_id: string
  version: string
  source_url: string | null
  effective_from: string | null
  effective_to: string | null
  indexed_chunk_count: number
  indexed_at: string
}

interface KnowledgeDocumentListDTO {
  total: number
  items: IndexedKnowledgeDocumentDTO[]
}

export interface KnowledgeDocumentList {
  total: number
  items: IndexedKnowledgeDocument[]
}

export async function getIndexedKnowledgeDocuments(limit = 100): Promise<KnowledgeDocumentList> {
  if (apiMode === 'mock') return { total: 0, items: [] }
  const dto = await requestJson<KnowledgeDocumentListDTO>(`/api/knowledge/documents?limit=${limit}&offset=0`)
  return {
    total: dto.total,
    items: dto.items.map((item) => ({
      documentId: item.document_id,
      title: item.title,
      documentType: item.document_type,
      jurisdictionId: item.jurisdiction_id,
      version: item.version,
      sourceUrl: item.source_url,
      effectiveFrom: item.effective_from,
      effectiveTo: item.effective_to,
      indexedChunkCount: item.indexed_chunk_count,
      indexedAt: item.indexed_at,
    })),
  }
}
