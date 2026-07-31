// Front-end API errors. Each carries a stable code (never echoes an untrusted
// upstream body) plus whether the failure was a network-level one.

export class ApiClientError extends Error {
  constructor(
    public readonly code: string,
    message: string,
    public readonly status: number,
    public readonly isNetwork: boolean = false,
  ) {
    super(message)
    this.name = 'ApiClientError'
  }
}

// Raised when the backend response does not satisfy the expected contract
// (missing core fields, unknown `final_status`, wrong collection shapes). This
// is surfaced as an explicit "前后端接口契约不一致" state — never disguised as a
// generic network error or a silent success.
export class ContractMismatchError extends Error {
  constructor(
    public readonly detail: string,
    public readonly path: string = '/api/requirement-relations/analyze-hybrid',
  ) {
    super(`前后端接口契约不一致：${detail}`)
    this.name = 'ContractMismatchError'
  }
}
