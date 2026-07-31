// Front-end API error. Carries a stable code (never echoes an untrusted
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
