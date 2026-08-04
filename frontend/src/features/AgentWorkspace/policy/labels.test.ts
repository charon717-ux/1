import { describe, expect, it } from 'vitest'

import {
  buildCitation,
  formatDate,
  jurisdictionLabel,
  locatorDescription,
} from './labels'

describe('labels — formatDate', () => {
  it('formats an ISO date as 年月日', () => {
    expect(formatDate('2024-01-01')).toBe('2024年1月1日')
    expect(formatDate('2018-03-12')).toBe('2018年3月12日')
  })

  it('returns null for a null value', () => {
    expect(formatDate(null)).toBeNull()
  })

  it('returns the original value when it is not a parseable date', () => {
    expect(formatDate('unknown')).toBe('unknown')
  })
})

describe('labels — locatorDescription (honesty: never fabricates a page)', () => {
  it('describes a page locator with start and end', () => {
    expect(locatorDescription({ locatorType: 'page', pageStart: 12, pageEnd: 14 } as never)).toBe('第 12–14 页')
  })

  it('describes a single-page locator', () => {
    expect(locatorDescription({ locatorType: 'page', pageStart: 12, pageEnd: null } as never)).toBe('第 12 页')
  })

  it('describes a section locator, with/without title', () => {
    expect(locatorDescription({ locatorType: 'section', sectionTitle: '第三章' } as never)).toBe('章节：第三章')
    expect(locatorDescription({ locatorType: 'section', sectionTitle: null } as never)).toBe('章节（未提供标题）')
  })

  it('describes a paragraph locator', () => {
    expect(locatorDescription({ locatorType: 'paragraph', paragraphStart: 3, paragraphEnd: null } as never)).toBe('第 3 段')
  })

  it('describes a character_range locator', () => {
    expect(locatorDescription({ locatorType: 'character_range', characterStart: 100, characterEnd: 200 } as never)).toBe('字符 100–200')
  })

  it('describes an entire-file locator', () => {
    expect(locatorDescription({ locatorType: 'file' } as never)).toBe('整篇文件')
  })

  it('NEVER fabricates a page/section for unavailable — honest message only', () => {
    const text = locatorDescription({ locatorType: 'unavailable' } as never)
    expect(text).toContain('无法定位')
    expect(text).not.toMatch(/第\s*\d+\s*页/)
  })

  it('returns null for a null locator', () => {
    expect(locatorDescription(null)).toBeNull()
  })
})

describe('labels — jurisdictionLabel', () => {
  it('joins country, province, city, district, named regions', () => {
    expect(
      jurisdictionLabel({
        countryCode: 'CN',
        provinceCodes: ['31'],
        cityCodes: [],
        districtCodes: [],
        namedRegions: ['全市'],
        organizationScope: null,
        scopeDescription: null,
        extractionSource: null,
        confidence: null,
        requiresHumanReview: false,
      }),
    ).toBe('CN 31 全市')
  })

  it('falls back to scopeDescription when no parts', () => {
    expect(
      jurisdictionLabel({
        countryCode: null,
        provinceCodes: [],
        cityCodes: [],
        districtCodes: [],
        namedRegions: [],
        organizationScope: null,
        scopeDescription: '全国范围',
        extractionSource: null,
        confidence: null,
        requiresHumanReview: false,
      }),
    ).toBe('全国范围')
  })

  it('returns null when no scope', () => {
    expect(jurisdictionLabel(null)).toBeNull()
  })
})

describe('labels — buildCitation (limited, never fabricates page)', () => {
  it('includes title, document number, version label and locator', () => {
    const citation = buildCitation(
      {
        evidenceId: 'EVID-1',
        documentId: 'DOC-1',
        policyId: 'P1',
        versionId: 'V1',
        title: '测试规章',
        documentNumber: 'DOC-1',
        issuingAuthorities: [],
        locator: { locatorType: 'page', pageStart: 12 } as never,
        excerpt: null,
        jurisdictionScope: null,
        publicationDate: null,
        effectiveFrom: null,
        effectiveTo: null,
        policyStatus: 'effective',
        applicability: null,
        retrievalScore: null,
        rerankScore: null,
        sourceUrl: null,
        sourceDocumentHash: null,
        evidenceSupportStatus: null,
        requiresHumanReview: false,
        reviewFindings: [],
        reviewResult: null,
      },
      { versionLabel: '2024年版' },
    )
    expect(citation).toContain('《测试规章》')
    expect(citation).toContain('（DOC-1）')
    expect(citation).toContain('2024年版')
    expect(citation).toContain('第 12 页')
  })

  it('truncates a long excerpt to 120 chars without inventing a page', () => {
    const longExcerpt = '甲'.repeat(200)
    const citation = buildCitation({
      evidenceId: 'EVID-1',
      documentId: 'DOC-1',
      policyId: 'P1',
      versionId: 'V1',
      title: '测试规章',
      documentNumber: null,
      issuingAuthorities: [],
      locator: { locatorType: 'unavailable' } as never,
      excerpt: longExcerpt,
      jurisdictionScope: null,
      publicationDate: null,
      effectiveFrom: null,
      effectiveTo: null,
      policyStatus: 'effective',
      applicability: null,
      retrievalScore: null,
      rerankScore: null,
      sourceUrl: null,
      sourceDocumentHash: null,
      evidenceSupportStatus: null,
      requiresHumanReview: false,
      reviewFindings: [],
      reviewResult: null,
    })
    expect(citation).toContain('…')
    expect((citation.match(/甲/g) ?? []).length).toBeLessThanOrEqual(120)
    expect(citation).not.toMatch(/第\s*\d+\s*页/)
  })
})
