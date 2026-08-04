import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { ApplicabilityExplanation } from './ApplicabilityExplanation'
import { makeApplicability, makeVersion } from './testFixtures'

describe('ApplicabilityExplanation', () => {
  it('shows an honest empty state when no applicability is attached', () => {
    render(<ApplicabilityExplanation applicability={null} />)
    expect(screen.getByText(/未附带适用性判定/)).toBeInTheDocument()
  })

  it('renders the composite verdict and the three dimension verdicts', () => {
    render(<ApplicabilityExplanation applicability={makeApplicability()} />)
    expect(screen.getByText('综合适用性')).toBeInTheDocument()
    // composite + 3 dims are all '适用' for a fully-applicable verdict
    expect(screen.getAllByText('适用').length).toBeGreaterThanOrEqual(4)
    expect(screen.getByText('日期适用性')).toBeInTheDocument()
    expect(screen.getByText('地区适用性')).toBeInTheDocument()
    expect(screen.getByText('版本适用性')).toBeInTheDocument()
  })

  it('ALWAYS shows reasons, including an honest placeholder when empty', () => {
    render(<ApplicabilityExplanation applicability={makeApplicability({ reasons: [] })} />)
    expect(screen.getByText('（无具体说明）')).toBeInTheDocument()
  })

  it('labels confidence as a rule verdict, not legal odds', () => {
    render(<ApplicabilityExplanation applicability={makeApplicability({ confidence: 0.8 })} />)
    expect(screen.getByText('规则判断置信度：')).toBeInTheDocument()
    expect(screen.getByText('80%')).toBeInTheDocument()
    expect(screen.getByText(/基于规则引擎，非法律意见/)).toBeInTheDocument()
  })

  it('shows an abstention cue (never "confirmed conflict") for a non-current version axis', () => {
    render(<ApplicabilityExplanation applicability={makeApplicability({ status: 'superseded', versionApplicability: 'superseded' })} />)
    expect(screen.getByText(/系统未自动判定其正确性/)).toBeInTheDocument()
  })

  it('shows a human-review note when the version flags requiresHumanReview', () => {
    render(
      <ApplicabilityExplanation
        applicability={makeApplicability()}
        version={makeVersion({ requiresHumanReview: true })}
      />,
    )
    expect(screen.getByText(/元数据标注需人工复核/)).toBeInTheDocument()
  })
})
