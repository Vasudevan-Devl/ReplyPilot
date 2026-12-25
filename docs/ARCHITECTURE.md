# ReplyPilot
FastAPI serves a same-origin browser app and versioned JSON API. Browser requests authenticate with an expiring access cookie and a revocable database session. Mutations require a custom header and matching origin. A business identifier selects a membership, never a permission. The server resolves the current role for each request. See PRD.md for the target product scope.
