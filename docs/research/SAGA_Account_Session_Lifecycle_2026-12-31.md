# Rúnrit — account and session lifecycle hardening

**Sága | RuneForgeAI Research Skald**  
**Date:** 2026-12-31  
**Status:** Source-review finding; remediation proposed, not implemented or deployed.  
**Reviewed source:** `ce73fb8bc5c5bc9368631a5ff2b283b385334800` (main).

## Summary

A defensive review identified a gap in the coupling between administrative password reset, session revocation and first-entry recovery authorization. Credential rotation should reliably establish a new account security boundary, not merely update a credential record. The priority is high where rotation is intended to terminate existing access. The source finding is not evidence of a real account compromise or the behavior of a particular installed server.

This public engineering report records the remediation requirements and regression contract; detailed source-level evidence and any installation-specific information are retained in the owner's private audit. No live account, credentials or sessions were tested.

## Required behavior

1. An administrative password reset must invalidate all previously issued human-account sessions before the reset is reported successful.
2. First-entry recovery must require both an account in the expected recovery state and a newly authenticated, authorized recovery session. Enforce this on the server for every state-changing request, independent of the UI.
3. An ordinary password change must verify the current credential; changes to authentication state must invalidate old credentials and sessions according to an explicit policy.
4. Account closure must invalidate existing sessions and prevent new sessions. A recovery transition must not accidentally reopen an account.
5. Human-account sessions, agent seats and API/rune credentials are distinct authorization mechanisms. Document their independent revocation paths; do not silently expand a human password reset into agent authorization changes.

## Recommended implementation

- Establish a single durable account credential generation (monotonic integer or equivalent unpredictable epoch). Bind each session to the credential generation authenticated at issuance.
- Update the password hash, recovery state and credential generation in one transaction. If session records share the same transactional store, revoke them in that transaction as well. If they do not, the generation check must remain the authoritative deny boundary while cleanup retries.
- Validate session expiry, account state and generation against authoritative state at the server request boundary. Do not allow stale process-local caches to extend access after a successful reset. Reject inconsistent state rather than treating unavailable validation as successful.
- Serialize authentication against the generation that was actually verified; a login racing a password reset must not be able to bind an earlier credential verification to a later generation. Use a transactional compare-and-set or equivalent locking discipline.
- Treat recovery as an explicit state transition. A recovery session has only the capabilities intended for that stage, and successful password establishment atomically clears the recovery flag and invalidates the recovery session.
- Keep the legacy session migration conservative: records without a verifiable generation require reauthentication. Explain the expected sign-in disruption in release notes; avoid guessing authorization state from a timestamp.
- Ensure state-changing operations that are already in flight have a defined authorization boundary. Where strong revocation is required, validate generation again at the commit boundary.
- Make the operator-visible result truthful: a success receipt means the security boundary was established durably. A partial failure must not be presented as complete.

## Regression and acceptance contract

Use isolated temporary databases and synthetic accounts, never real sessions or production credentials.

| Case | Required result |
|---|---|
| Administrative reset with multiple existing sessions | Every pre-reset session is rejected after successful reset. |
| Correct fresh recovery authentication | Recovery permits only intended first-entry actions. |
| Recovery completed | Old recovery session and prior ordinary sessions are invalid; normal fresh authentication succeeds. |
| Ordinary account recovery-state mismatch | Recovery action rejected without mutation. |
| Closed or disabled account | Existing and new sessions rejected; no state resurrection. |
| Normal password change | Incorrect current credential rejected; correct credential executes documented rotation policy. |
| Concurrent login/reset | No session from earlier credential verification survives the reset boundary. |
| Concurrent protected write/reset | Behavior meets explicit transactional revocation contract. |
| Failure during credential update | Transaction rolls back or leaves access explicitly denied; no false success. |
| Restart after reset | Revocation remains enforced across process restarts. |
| Legacy session without generation | Reauthentication required; no assumed migration authorization. |
| Separate agent credential | Independent documented lifecycle, no unintended grants or revocations. |

Add deterministic race tests using barriers rather than timing sleeps. Run the existing account, session, recovery and integrated application tests in addition to these new regressions. Test real HTTP request dispatch against the isolated application, not just helper methods. Record exact commit, test command, test counts and any baseline failures separately.

## Delivery order

1. Confirm the current source and database/session storage boundaries.
2. Add failing isolated lifecycle regressions.
3. Implement the smallest coherent atomic generation/revocation change, including recovery-state enforcement.
4. Verify the regression suite, migration and failure cases; obtain independent review.
5. Apply through the operator's normal deployment process only after approval, then verify actual revocation behavior using a dedicated test account. Document rollback and migration limitations.

Until a repaired version is verified, administrators performing access removal should verify session revocation independently rather than treating a password change as its own proof. No live configuration, service action, credentials, or account changes are authorized by this document.

## Closure criteria

A merged patch or passing unit test is not, by itself, proof of a deployed repair. Close the issue only with an identified release/commit, isolated integration and concurrency evidence, and operator-confirmed deployment verification. Keep the public changelog clear about the improved guarantees without publishing reproduction details for an unpatched installation.
