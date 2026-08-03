export class SessionPersistenceError extends Error {
  constructor(message: string, public readonly code: 'UNAVAILABLE' | 'QUOTA' | 'CORRUPTED') {
    super(message)
    this.name = 'SessionPersistenceError'
  }
}
