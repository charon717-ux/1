// Applicability evaluation request/response (Phase 4A endpoint).
//
// POST /api/policy-versions/{version_id}/applicability takes a query date and a
// jurisdiction id, and returns the deterministic `PolicyApplicability` verdict.

import type { PolicyApplicabilityDTO } from './policyEvidence'

export interface PolicyApplicabilityRequestDTO {
  query_date: string
  jurisdiction_id: string
}

export type { PolicyApplicabilityDTO }
