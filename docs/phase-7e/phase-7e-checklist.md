# Phase 7E — Implementation Checklist

| ID | Area | Requirement | Classification | Status |
|----|------|-------------|----------------|--------|
| A1 | Auth | Registration and login | VERIFIED_EXISTING | |
| A2 | Auth | Invalid credentials handling | VERIFIED_EXISTING | |
| A3 | Auth | Session creation and rotation | VERIFIED_EXISTING | |
| A4 | Auth | Session expiry enforcement | VERIFIED_EXISTING | |
| A5 | Auth | Session recovery behavior | VERIFIED_EXISTING | |
| A6 | Auth | Logout and cookie clearing | VERIFIED_EXISTING | |
| A7 | Auth | Session revocation | VERIFIED_EXISTING | |
| A8 | Auth | Cookie security attributes | VERIFIED_EXISTING | |
| A9 | Auth | CSRF protection | VERIFIED_EXISTING | |
| A10 | Auth | Origin validation | VERIFIED_EXISTING | |
| A11 | Auth | Auth rate limits | VERIFIED_EXISTING | |
| A12 | Auth | Unauthorized API access (401) | VERIFIED_EXISTING | |
| B1 | Authz | Cross-user project access blocked | VERIFIED_EXISTING | |
| B2 | Authz | Cross-user source/document/plan/job/export access blocked | VERIFIED_EXISTING | |
| B3 | Authz | ID substitution returns 404 | VERIFIED_EXISTING | |
| C1 | Tour | First-time display | VERIFIED_EXISTING | |
| C2 | Tour | Skip behavior | VERIFIED_EXISTING | |
| C3 | Tour | Restart behavior | VERIFIED_EXISTING | |
| C4 | Tour | Completion persistence across refresh | VERIFIED_EXISTING | |
| C5 | Tour | Persistence across logout/login | NEEDS_VERIFICATION | |
| D1 | Edit | Section editing and save/reload | VERIFIED_EXISTING | |
| D2 | Edit | Rich-text persistence | VERIFIED_EXISTING | |
| D3 | Edit | Optimistic concurrency | VERIFIED_EXISTING | |
| D4 | Edit | Concurrent editing conflicts | VERIFIED_EXISTING | |
| D5 | Edit | User-edited section preservation | VERIFIED_EXISTING | |
| D6 | Edit | Immutable version creation | VERIFIED_EXISTING | |
| D7 | Edit | Version history and comparison | VERIFIED_EXISTING | |
| D8 | Edit | Rollback | VERIFIED_EXISTING | |
| E1 | Export | Markdown export verified | VERIFIED_EXISTING | |
| E2 | Export | DOCX export verified | VERIFIED_EXISTING | |
| E3 | Export | PDF export verified | VERIFIED_EXISTING | |
| E4 | Export | Formatting preservation (headings, lists, tables, links, bold/italic/strike) | VERIFIED_EXISTING | |
| E5 | Export | Unicode and empty/malformed handling | VERIFIED_EXISTING | |
| E6 | Export | SHA-256 sidecars | VERIFIED_EXISTING | |
| F1 | Intel | Findings generation | VERIFIED_EXISTING | |
| F2 | Intel | Proposal creation and evidence | VERIFIED_EXISTING | |
| F3 | Intel | Approval and rejection | VERIFIED_EXISTING | |
| F4 | Intel | Version creation after approval | VERIFIED_EXISTING | |
| F5 | Intel | Rollback and user-edited protection | VERIFIED_EXISTING | |
| F6 | Intel | Unauthorized approval attempts | VERIFIED_EXISTING | |
| G1 | Jobs | Queued/running/successful/failed jobs | VERIFIED_EXISTING | |
| G2 | Jobs | Retry and cancellation | VERIFIED_EXISTING | |
| G3 | Jobs | Worker interruption and restart | VERIFIED_EXISTING | |
| G4 | Jobs | Stale-job reconciliation | VERIFIED_EXISTING | |
| G5 | Jobs | Duplicate job prevention / idempotency | VERIFIED_EXISTING | |
| G6 | Jobs | Job ownership and authorization | VERIFIED_EXISTING | |
| H1 | UI | Responsive: desktop/tablet/mobile | NEEDS_VERIFICATION | |
| I1 | Infra | Docker Compose service health | VERIFIED_EXISTING | |
| I2 | Infra | Service restart behavior | NEEDS_VERIFICATION | |
| I3 | Infra | Database persistence across restarts | VERIFIED_EXISTING | |
| I4 | Infra | Migration safety | VERIFIED_EXISTING | |
| J1 | DB | PostgreSQL backup procedure | IMPLEMENTATION_MISSING | |
| J2 | DB | Isolated restore test | IMPLEMENTATION_MISSING | |
| J3 | DB | Backup integrity verification | IMPLEMENTATION_MISSING | |
| K1 | Security | General API rate limiting | IMPLEMENTATION_MISSING | |
| K2 | Security | Content Security Policy header | IMPLEMENTATION_MISSING | |
| K3 | Security | Beat scheduler reliability | PARTIALLY_IMPLEMENTED | |
| K4 | Security | Operational logging and monitoring | PARTIALLY_IMPLEMENTED | |
| K5 | Security | Password reset / email | BLOCKED_EXTERNAL_DEPENDENCY | |
