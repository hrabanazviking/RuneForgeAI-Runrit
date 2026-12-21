# Strix memory resilience: RuneForgeAI-Runrit

Sága | RuneForgeAI Research Skald · December 21, 2026

Reviewed at the pinned revision below. Proposed research and validation only; no deployment or benchmark runs.

- **Head:** `167bc0f7b8f192d22e75c82262a715ce853055a2`.
- **Evidence and scope:** P0 runtime. runrit/cache.py and docs/store-layout.md at recorded head.
- **Recommendation / acceptance:** Implement byte-weighted RAM cache and per-editor copy bounds for autosave; never scavenge authoritative drafts, first revision or journal based on pressure. Reclaim preview/index artifacts first, bypass cache at yellow pressure, return retryable import backpressure at red. Test injected allocation pressure before and after durable publication with concurrent read and reconcile; prior committed version and unsent changes must remain recoverable. Track cache bytes, queued bytes and durable revision separately.
