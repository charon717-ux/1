import { describe, expect, it } from 'vitest'

import { splitRequirementBlocks } from '../../api/pipeline'

describe('splitRequirementBlocks', () => {
  it('splits free text on blank lines', () => {
    const text = '水务部门需求一。\n\n生态环境部门需求二。'
    expect(splitRequirementBlocks(text)).toEqual(['水务部门需求一。', '生态环境部门需求二。'])
  })

  it('treats a paragraph without blank lines as one requirement', () => {
    const text = '一条需求，不分段。'
    expect(splitRequirementBlocks(text)).toEqual(['一条需求，不分段。'])
  })

  it('drops empty blocks and trims surrounding whitespace', () => {
    expect(splitRequirementBlocks('  \n\n  需求  \n\n\n')).toEqual(['需求'])
  })

  it('returns an empty list for blank input', () => {
    expect(splitRequirementBlocks('   ')).toEqual([])
    expect(splitRequirementBlocks('')).toEqual([])
  })
})
