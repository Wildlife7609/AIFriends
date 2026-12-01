# Google login spike (M0)

Status: M0a prototype evaluation completed; django-allauth is selected for M1. M0b (fresh Google authentication) is deferred and gates only optional first-password setup or other operations needing that proof. Prototype outcomes do not constitute production readiness; M1 must meet the release gates below.

## Scope and decision

The existing Django User and SimpleJWT refresh endpoint can support a Google login handoff without putting tokens into a redirect URL. Use django-allauth with selectively mounted Google provider routes and a narrowly scoped adapter to the existing JWT session for M1. One real login succeeded using an isolated test page and same-origin proxy; the existing Vue build then recovered the login session against the isolated backend. M1 must implement and test the full production integration.

django-allauth provides social account storage and adapter hooks, but adds a Django session and account lifecycle that must be integrated and tested. Alternatives were compared on paper: google-auth verifies ID tokens but is not a complete OAuth flow, and a hybrid could use allauth for login and linking plus a dedicated OIDC reauthentication flow. The hybrid remains a candidate for M3; it must independently validate state, nonce, subject and freshness. Neither library alone solves reauthentication or the SPA handoff.

## Local experiments

### Real tests — 2026-11-21

- **Login:** A test Google account completed allauth login using a local HTTP proxy and isolated SQLite database. The Vue production build recovered the login session; the isolated server did not provide the default avatar.
- **Cookie:** The browser supplied a refresh cookie. The diagnostic returned HTTP 200, HttpOnly=true, SameSite=Lax, Path=/ and Secure=false, with rotation and rejection of the old token. Refresh was invoked server-side by the diagnostic; production HTTPS and other browsers are not covered.
- **Redirects:** A real callback and JWT bridge redirected to local paths without credential-like query parameters or fragments. Google's incoming authorization-code callback is separate.
- **Email collision:** The original prototype showed a signup form without creating or linking an account. After adding a prototype adapter, a real callback returned `error=email_conflict`; the isolated database still had one existing user and no Google link.
- **Signup closed:** A real callback with selective Google routes redirected with `error=signup_closed`; no user or identity was created.
- **Cancellation and expiry:** With an actual Google consent prompt, the user selected Cancel and returned to the local app with `error=google_cancelled`. With the isolated state TTL temporarily set to five seconds, the user waited at least ten seconds and approved; the callback returned `error=google_state_invalid`.
- **New-user signup:** With signup enabled and selective Google routes, a real Google login and refresh succeeded. The isolated database contained one user, one Google identity and an unusable password. The same Google identity then logged in and refreshed with signup disabled; the database still contained one user and one Google link.

No credential or token values were recorded.

### Mocked tests

Experiments ran against an isolated temporary SQLite database, with synthetic identities and keys. No actual Google service or production database was used.

- Loaded django-allauth 65.22.1 and its Google provider in the project's Django settings, ran migrations, and stored a mock Google subject mapped to a User.
- A **mock callback**, not the real allauth callback, issued a SimpleJWT refresh cookie and redirected to a URL without tokens. The existing refresh endpoint issued an access token, rotated the refresh cookie, and rejected reuse of the previous token. Django's test client does not validate browser cookie policies.
- A second experiment exercised the **actual allauth login and callback views** for an existing mock SocialAccount, while replacing Google's authorization-code exchange with a mock. Allauth established a Django session; a temporary proof-of-concept bridge then issued the existing JWT cookie and logged out the Django session. The refresh endpoint accepted the cookie and a replay of OAuth state did not result in a second successful login. That particular mocked experiment did not call Google or exercise browser cookie policy.
- With google-auth and a locally generated RSA key and mocked certificate endpoint, verified a valid test ID token and rejection of wrong audience, expired token and wrong issuer. This does not test real Google certificates or Google login.

Code inspection of allauth 65.22.1 matters for security review: its Google provider's built-in reauthentication action requests `prompt=select_account consent`, which should not be assumed to force fresh user authentication. Its authorization-code callback skips ID-token signature verification when it fetched the token directly over TLS, following its documented interpretation of OIDC; this is known standards-permitted behavior, not by itself evidence of a vulnerability. M1 will use this library behavior for the server-to-server code exchange rather than add a custom verifier; tokens received through any other path must be verified according to that path's requirements. Independently verify the actual checks performed for issuer, audience, expiry, state and nonce; do not assume their presence from this exception.

The application must separately validate flow-specific state, nonce, subject binding, audience configuration and any email policy. An email address is not an account identifier and is not used to merge accounts. Google documents the stable `sub` identifier and ID-token claims at https://developers.google.com/identity/openid-connect/openid-connect.

## Handoff and reauthentication

- Proposed handoff: backend callback sets the existing HttpOnly refresh cookie and redirects to a fixed frontend completion route; Vue calls the existing refresh endpoint. Do not place access, refresh or Google tokens in the URL.
- Production frontend and backend are same-origin. Local development currently uses `localhost:5173` and `127.0.0.1:8000`; these have different cookie sites. Test and align development hosts or use a same-origin proxy. Verify SameSite, Secure, cookie domain, CORS and browser behavior in real browsers.
- A fresh callback and one-time state establish flow integrity, not proof of recent authentication. Do not treat them as reauthentication. The accepted deletion policy is documented in the M1 checklist.
- Google documents an optional `auth_time` claim that can be requested and requires configuration: https://developers.google.com/identity/openid-connect/openid-connect and https://developers.google.com/identity/siwg/security-bundle. Verify its actual availability and semantics for the configured client and reauthentication request. Check the verified claim, nonce, state, expected bound `sub`, freshness and operation purpose. Fail closed when the required proof is absent; do not fall back to state alone.

## Real-test acceptance criteria

Use a separate test Google Cloud project, a web OAuth client in Testing mode and two test Google accounts. Register only the actual local callback URI, and store the client secret in an untracked environment variable or local environment file; do not put it in this document, source control or logs. Configure the local Vite server to proxy `/api` and the chosen OAuth start and callback paths to Django, so the browser sees a single `localhost:5173` origin. Confirm the exact backend URL paths before registering the callback. Do not enable this proxy configuration in production.

### M0a: provider integration and browser handoff — gates M1

Timebox implementation comparison to half a working day, extendable once to a full day if there is a concrete unresolved test. Exercise the actual allauth Google callback with test accounts. If allauth passes the security, integration and browser gates without substantial unsupported overrides, a documented comparison of official-library-based alternatives is sufficient; implement an alternative only if a material blocker or unanswered risk justifies it. Record dependency and maintenance cost, adapters, callback and redirect changes, `SOCIALACCOUNT_*` settings, migrations, CSRF/state/nonce/PKCE handling, error cases and how the flow reaches the existing refresh endpoint.

Allauth passes if the backend handles authorization and callback without user-facing allauth pages, transfers the authenticated identity into the existing SimpleJWT flow without tokens in URLs, honors the registration switch, and can be integrated without extensive unsupported overrides. Alternatives are compared on paper, including protocol and security responsibilities; only implement another candidate if a material integration blocker arises.

Explicit acceptance items:

- A short-lived internal Django session is permissible only if its purpose, security and lifecycle are documented. Test cleanup after successful bridging and failures at every bridge step, including no leftover usable or half-authenticated session and correct cleanup when JWT issuance fails.
- Disable and test email-based authentication/automatic association, including `SOCIALACCOUNT_EMAIL_AUTHENTICATION` and any auto-connect behavior. A Google identity with the same email as an existing user must not silently log in or attach to that user.
- Control auto-signup and username generation through supported adapters/configuration; enforce `ALLOW_REGISTRATION`, unique generated usernames and safe concurrent creation.
- Expose only needed provider routes; disable or avoid exposing unwanted allauth account pages, email-management and logout routes. Test both intended and unintended paths.

Result: **prototype evaluation passed; allauth selected for M1**. Real login, registration on/off, same-email conflict, cancellation and short-TTL expiry were exercised. Vue error rendering, durable tests and staging/browser release checks remain M1 work; M0b remains independent.

### M0b: deferred reauthentication proof — gates optional password setup

Using an already signed-in Google test account, request `prompt=login` and the applicable freshness/claim parameters. Record whether Google prompts for credentials or another authentication factor; a prompt alone is not proof of a particular method. Verify the ID token cryptographically and check whether `auth_time` exists, represents a sufficiently recent authentication with reasonable clock skew, and is bound through the expected nonce and subject. Test a second Google account, stale or absent `auth_time`, state timeout and replay, user cancellation and wrong subject. Confirm what the deployed client and library actually support rather than assuming `max_age` or a particular claim is honored.

Result: **pending**. Fresh authentication is only accepted when the selected mechanism produces independently verifiable evidence meeting the configured freshness policy and all flow checks succeed.

### M0b: fallback decisions by operation

Default decisions when fresh authentication cannot be proven:

- **First password setup:** fail closed. No password may be added using only the existing session and a fresh authorization callback.
- **Unlinking (only if M2 resumes):** fail closed unless the user can complete another independently verified reauthentication method, such as an existing password, and retains a usable login method.
- **Account deletion (decision 2026-11-21):** for an authenticated user with no usable password and a linked Google account, allow deletion after username confirmation, ignoring leading and trailing whitespace in the submitted input. The user accepts that a stolen active session can cause deletion. Password-bearing accounts still require the current password. The final confirmation must describe the cascade and the approved flow must be tested before public Google registration. See the M1 checklist.

For first-password setup and unlinking, a weaker flow is not equivalent to fresh authentication and must not be treated as approved merely because it was tested.

Result: deletion policy decided; implementation and testing remain. M0b authentication and any alternative recovery mechanisms remain open.

### Browser and environment checks

- Verify callback redirect, refresh-cookie creation, frontend refresh and token rotation in a real desktop browser; inspect cookie attributes and request behavior without recording token values.
- Before release, repeat login on a mobile browser and verify HTTPS cookie behavior.
- Record local HTTP cookie behavior separately from production HTTPS behavior, including `Secure`, `SameSite`, host/domain, proxy routing and exact callback URI. A local HTTP test does not establish that a production Secure cookie works.
- Test cancellation, replay, existing linked user, registration disabled, and successful signup without exposing secrets or real user information in logs. After M0b resumes, test selection of the wrong Google account and a clear refusal.

## Remaining gates

| Work | Status | Evidence still needed |
| --- | --- | --- |
| Same-email independent signup | Open | M0a tested the previous rejection rule; M1 must create a separate user without linking or a signup form. |
| Registration disabled | Passed locally | Existing Google login remained available; add Vue error messaging. |
| JWT bridge failure cleanup | Partially tested | Original prototype left an authenticated Django session when token issuance failed. The revised prototype passed injected token, redirect and cookie creation failures; add durable tests to final integration. |
| Route exposure | Passed locally | Default allauth login page returned 200 and other account routes redirected. HEADLESS_ONLY makes provider login return 404. Selective Google routes passed a real new-user callback; anonymous and authenticated checks for login, logout, email and social-account pages returned 404. Final integration remains. |
| Cookies and redirect | Partially passed | Local browser supplied refresh cookie; diagnostic reported HttpOnly, SameSite=Lax, Path=/, Secure=false, rotation and replay rejection. Outgoing callback and bridge redirects contained no credential-like query parameters or fragments. Verify production HTTPS and one mobile login before release. |
| Actual Vue startup | Partially passed | The production-mode Vue build loaded under the local proxy and the user confirmed an authenticated state. Default avatar was absent in the stripped-down test server. Test routing, failure states and staging separately. |
| Cancellation, stale/replayed state | Passed locally | Real cancellation and short-TTL expiry returned fixed codes; add Vue messages and durable tests. |
| M0b reauthentication | Open | Verify authentication freshness and wrong-account handling separately; does not block M1. |
| Deployment | Open | Verify production database path and backup before migration; verify staging and HTTPS before rollout. |

## Milestones

- M1: Google registration and login; existing username/password login remains unchanged. Explain that Google login creates a separate account and self-service linking is unavailable.
- M2: Deferred until self-service binding demand justifies it. If resumed, first run a JWT-to-connect binding spike and define safe linking/unlinking and data-preservation rules. Manual linking is an optional, untested support process, not an M1 release gate; recovery of old accounts with already-lost passwords is out of scope.
- Optional future work: resume M0b only if adding first-password setup or another feature requiring Google reauthentication. Account deletion is covered by the M1 decision.
- M4: Case-insensitive username policy, historical conflict audit and any necessary migration.

These milestones can be feature-flagged independently. Database migrations and externally created Google configuration are not automatically reversible; rollback procedures must preserve newly created accounts and identity links.

## M1 implementation

The implementation checklist, approved deletion decision and release gates live in [Google login M1](../google-login-m1.md). M0b does not block M1 development or staging; public Google registration requires the approved account-deletion path to be implemented and tested.

## Decision record

- **Selected:** django-allauth with selectively mounted Google routes, custom fixed-code error handling and a short-lived, securely cleaned-up session bridge for M1. Policy updated: allow separate accounts with the same email, never automatically link by email. The M0a collision-rejection result is historical and does not validate the new signup policy; implement and test the new behavior. This is an implementation selection, not a production approval.
- **Alternatives:** google-auth plus an appropriate OAuth/OIDC flow implementation, or a hybrid using allauth for login/linking and a dedicated reauthentication flow. ID-token verification does not provide the whole authorization, linking or security flow.
- **Known risks:** actual Google reauthentication remains untested; local browser cookie behavior passed but HTTPS and other browsers remain untested. The prototype bridge cleanup passed three injected failure checks; preserve and broaden them in final integration. M1's server-to-server token exchange uses the library's documented TLS-based verification behavior, as decided above.
- **M1 impact:** select and harden callback/session handoff; preserve original login and registration switch. Do not advertise account linking before M2 exists.
- **M2 impact:** deferred until there is sufficient demand. If resumed, first test the JWT-to-connect binding flow and establish account ownership, conflict and data-preservation rules.
- **M3 impact:** first password setup is optional and deferred until after M0b; the M1 deletion policy is a separate accepted risk.

## Cleanup

The local temporary OAuth credentials, isolated databases and test servers were removed after M0a. The user confirmed the original M0 test OAuth client was deleted; the console was not independently inspected. A separate local M1 test client was later created, and its local temporary credential file was removed after testing. Delete that test client or rotate its secret when finished; use a distinct production client. M1 release gates are maintained in [Google login M1](../google-login-m1.md).
