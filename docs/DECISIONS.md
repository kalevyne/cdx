# Architecture Decision Log

Chronological record of significant decisions for CDX, including what was considered and cut. Newest at the bottom.

---

## 1. Box-native access control over dual NFT/Web3-wallet paradigm

**Decision**: Access control is Box OAuth only — engineers log in with their existing CalSol/university Box account. No wallet-based identity or NFT-gated access.

**Considered**: An earlier design paired Box-native auth with a parallel NFT/Web3-wallet access model on an XRPL EVM Sidechain.

**Why rejected**: Requiring every engineer to hold and manage a crypto wallet is a fatal adoption barrier for a volunteer student team with high annual turnover. Realistic adoption constraints outweigh technical elegance here.

---

## 2. IPFS excluded from v1

**Decision**: Files live in Box only; no IPFS pinning/mirroring layer.

**Why rejected**: Adds operational complexity (pinning, availability) without a problem it solves that Box + XRPL anchoring don't already cover for this use case.

---

## 3. Asset Administration Shell (AAS) export excluded from v1

**Decision**: No AAS export in v1.

**Why rejected**: Out of scope for the core problem (cross-subteam visibility + durable record); revisit only if a concrete downstream consumer needs it.

---

## 4. "Master Vehicle NFT" concept dropped

**Decision**: No NFT represents the vehicle or its components.

**Why rejected**: A Web3-native framing that doesn't map to a real need — CDX's honest value proposition is permanence/independence via hash anchoring, not asset representation or ownership semantics.

---

## 5. CAD visualization deferred past v1

**Decision**: The Phase 4 folder tree browser ships with file icons/metadata, not interactive CAD rendering. Click-to-explore CAD (select parts/systems, see who owns them) is a nice-to-have for a later phase.

**Why**: Priority is getting Box integration, the commit workflow, and XRPL anchoring solid first — that's the core value proposition. CAD visualization is valuable for team usability but isn't required to solve the stated problem (cross-subteam visibility + durable record) and would add significant scope (format support, rendering) before the fundamentals are proven.

**Status**: Confirmed for v1 scope (2026-08-04).

---

## 6. XRPL network strategy: testnet in dev, mainnet at launch

**Decision**: Development and CI anchor to XRPL Testnet. Production anchoring switches to mainnet once the system is trusted enough for real records.

**Why**: Avoids real XRP costs and mainnet noise during iteration while keeping the anchoring code path identical (network selected via `XRPL_NETWORK` env var) so the switch at launch is a config change, not a rewrite.

**Open**: Who custodies the signing wallet (a CalSol officer, a CDA-provided account, a project secrets manager) is not yet decided. Must be resolved before Phase 3 implementation goes beyond testnet, and definitely before any mainnet anchoring.

**Status**: Tentative (2026-08-04) — network strategy agreed, wallet custody still open.

**Update (2026-12-03) — mainnet is a configuration switch**: Mainnet anchoring is supported, not refused in code: `XRPL_NETWORK=mainnet` plus `XRPL_MAINNET_WALLET_SEED`. Custody mechanism: the seed lives only in the deployment host's secret settings (an environment variable), held by whoever operates the deployment; it is never stored in the database or shown in the UI. Each network has its own seed setting, so a testnet seed can't anchor to mainnet by mistake. *Which* person or organization holds the mainnet wallet (a CalSol officer, a CDA-provided account) is still the team's call at launch, and moving it is a change of that one secret. Testnet remains the default everywhere, including CI.

---

## 7. Hosting/deployment target — open

**Decision**: Not yet made.

**Candidates**: AWS (CalSol has existing familiarity), or Berkeley-campus/CDA-provided infrastructure.

**Why open**: No pressure to decide yet since Phases 1–2 don't require a production deployment target. Backend should stay twelve-factor (config via env vars) so the eventual choice doesn't require rework.

**Status**: Open (2026-08-04) — revisit before Phase 3–4 deployment planning.

---

## 8. XRPL transaction type for anchoring — open

**Decision**: Not yet made.

**Candidates**: A minimal-value `Payment` transaction, or an `AccountSet` transaction (no value transfer) — both support a `Memo` field.

**Why open**: Doesn't block Phase 1–2 work; needs to be settled before Phase 3 (XRPL anchoring) implementation starts.

**Status**: Resolved: `Payment` for the demo (#9, #12), then `AccountSet` from 2026-12-03 (#12).

---

## 9. Scope compression and provisional defaults for the 2026-09-18 demo deadline

**Decision**: A hard external deadline of 2026-09-18 was set with almost no code yet written. For that deadline only, presentability is weighted slightly above full operational completeness — this does not mean faking functionality; real Box integration, hashing, and XRPL testnet anchoring must actually work, just that visual polish and a working demo narrative get equal or greater priority than round out every feature.

**Cut/deferred past the demo**: Phase 5 (webhooks, DAG visualization) is deferred past 2026-09-18. The demo's sponsor-facing view is a lightweight read-only summary page, not the full sponsor feature set envisioned for later. Full CAD visualization stays deferred per decision #5.

**Provisional defaults to unblock #6/#7/#8 for the demo** (time-boxed choices, not final production decisions):

* **XRPL transaction type (#8)**: use a `Payment` transaction with a minimal amount. Most legible to a non-technical audience ("this is a real transaction on the public ledger") and the simplest to implement under time pressure.
* **Wallet custody (#6)**: a project-controlled XRPL Testnet wallet for the demo. Mainnet launch and its custody question remain open and are explicitly out of scope for 2026-09-18.
* **Hosting (#7)**: managed platforms (e.g. Vercel for the frontend, Railway/Render for the backend, a managed Postgres such as Neon/Supabase) rather than self-managed AWS or campus infrastructure, to avoid spending scarce days on ops. AWS/Berkeley/CDA infrastructure stays the candidate for the long-term target after the demo.

**Why**: With an 18-day runway and no existing code, every day spent deliberating is a day not spent building. These defaults were chosen for being cheap, reversible, and fast to stand up — not necessarily the eventual production choice. See `docs/TIMELINE.md` for the checkpoint schedule and budget this scope maps to.

**Status**: Provisional, scoped to the 2026-09-18 deadline (2026-08-31). Long-term mainnet custody and hosting decisions remain open per #6/#7.

---

## 10. Box auth: OAuth 2.0 User Authentication instead of a CCG service account

**Decision**: The backend authenticates to Box via OAuth 2.0 (User Authentication), acting as whichever Box account completes a one-time authorization (`backend/scripts/box_oauth_setup.py`), instead of an independent Client Credentials Grant (CCG) service account.

**Considered**: The original plan (`docs/ARCHITECTURE.md`) was a CCG service account, invited as a collaborator into CalSol's folders.

**Why rejected**: A service account wasn't available to the project in time for the demo. OAuth 2.0 User Authentication works with the Box access the project already has.

**Trade-off accepted**: The backend no longer has an independent service-account identity — it acts as whichever Box account authorized it, inheriting that account's own folder access instead of needing an explicit collaborator invite. This is weaker than a service account: it's tied to one person's continued access, not a durable team-owned identity. Revisit once a team-owned identity is available — don't let this become permanent by default.

**Status**: Active (2026-09-28). Superseding decision — `docs/ARCHITECTURE.md` was updated to match on 2026-09-30.

---

## 11. Engineer login identifies the engineer; Box I/O stays on the backend's connection

**Decision**: Engineers log in with Box OAuth 2.0 using the same Box app as the backend (`backend/app/services/box_login.py`). At login, CDX reads who they are and checks that *their own* Box account can see the Dashboard root folder — if not, login is refused. Their Box token is then discarded; the session cookie only holds their Box user ID, name, and login. All Box reads/writes afterwards go through the backend's own connection (decision #10).

**Considered**: Keeping each engineer's Box token server-side and making every Box call as them, so Box's per-folder permissions apply to each request.

**Why not (yet)**: It needs server-side token storage per user, refresh handling, and re-login flows — days of work the deadline didn't have — and CalSol's dashboard tree is shared by all subteams anyway. The root-folder check keeps access Box-native (whoever CalSol shares the folder with can log in; removing someone in Box locks them out at their next login) without per-request delegation.

**Trade-off accepted**: Within the dashboard tree, a logged-in engineer can see anything the backend's account can, not just what their own Box account can. Revisit if subteams ever need folders hidden from each other.

**Status**: Active (2026-09-30).

---

## 12. Anchor transaction details: AccountSet from the project wallet, text memos

**Decision**: Implementing #9's provisional `Payment` choice, each CDX commit is anchored by a 1-drop Testnet `Payment` from the project wallet to a second project-controlled Testnet account (`XRPL_ANCHOR_DESTINATION`), carrying `cdx/commit-id`, `cdx/sha256` and (if present) `cdx/design-review-sha256` memos as hex-encoded UTF-8 text. Anchoring runs in a background task after the commit is saved; the network is stored per commit so explorer links and verification stay correct if the network ever changes. `XRPL_NETWORK=mainnet` is refused in code until #6 (custody) is decided.

**Why**: XRPL rejects a `Payment` to the sending account itself (`temREDUNDANT`), so a Payment needs some other destination; a second faucet-funded account costs nothing on Testnet. Text memos (rather than raw 32-byte hash data) make the hash readable as-is on public explorers, which is the demo's "here's the hash on a public ledger" moment. `AccountSet` (#8's other candidate) would avoid the destination entirely and remains the simplest switch if the second account becomes a nuisance.

**Status**: Active for the Testnet demo (2026-09-30). Revisit alongside #6 before mainnet.

**Update (2026-12-03) — switched to `AccountSet`**: Anchors are now `AccountSet` transactions from the project wallet that set no flags or fields, carrying the same memos. This removes the second account (`XRPL_ANCHOR_DESTINATION`), so one wallet seed is the only XRPL key a deployment needs, and each anchor costs only the network fee instead of fee + 1 drop. Verification reads memos from any transaction type, so anchors made earlier as `Payment`s still verify. Trade-off: explorers label the transaction "AccountSet" rather than "Payment", which is less self-explanatory to a non-technical viewer; the readable `cdx/sha256` memo is what the demo points at either way.

---

## 13. In-app previews for simple file types, relayed through the backend with hard limits

**Decision**: Clicking a file in the browser (or "Preview" on a CDX commit, which shows the exact version that commit recorded) opens it in the app: images, PDFs, Markdown, CSV/TSV and plain text/code. Everything else, CAD included, gets "no preview, download instead" — #5 still stands. The bytes come from Box on demand and are relayed by the backend (`GET /api/files/{id}/preview`); CDX stores no file content and no preview cache server-side.

**Limits, and why these numbers**:
- **20 MB hard cap per preview**, enforced by the server before it downloads anything (`MAX_PREVIEW_BYTES`). It is deliberately independent of the upload limit (50 MB when this was written, since lifted by #14): a click on a multi-gigabyte file must still cost the server nothing. 20 MB covers real design-review PDFs and photos. Text, Markdown and CSV stop at 2 MB in the frontend, because rendering them in the page is what gets slow.
- **Downloads and previews are streamed**, 64 KB at a time. Before this, every download read the whole file into memory, so a handful of simultaneous 50 MB downloads could exhaust a 512 MB instance.
- **At most 8 relayed at once** (`MAX_CONCURRENT_DOWNLOADS`); the next request gets a 503 immediately and the frontend retries. This keeps slow Box downloads from occupying the worker threads the rest of the API shares.
- **Browser-side caching with revalidation** (`ETag` = Box version ID, `Cache-Control: private, no-cache`): re-opening an unchanged file costs one Box metadata call and no download, and a logged-out browser can't read files from its cache. The frontend also waits 150 ms before fetching and cancels on navigation, so flicking through a folder downloads only the file you stop on.

**Safety**: file content is always served as `application/octet-stream` + `attachment` + `nosniff`, and the frontend renders it from memory. Uploaded HTML is shown as source, SVG only as an `<img>`, Markdown without raw HTML or images — an uploaded file can't run script in a logged-in session.

**Considered**: redirecting the browser to Box's temporary download URL (no bytes through our server at all). Rejected for now: the frontend would talk to Box directly, which the architecture rules out, and it needs CORS configured on the Box app. It is the escape hatch if relaying ever becomes the bottleneck.

**Known limit**: every Box call uses the backend's one Box account (#10), so all users share its API rate limit (Box documents roughly 1,000 calls/minute per user). The caching above keeps previews well under that for a team of CalSol's size; there is no per-user rate limit yet.

**Status**: Active (2026-10-05).

---

## 14. Large files: Box chunked uploads, spooled to disk, 2 GB default limit

**Decision**: CDX commits of 20 MB and up go to Box through its chunked upload API (an upload session, parts of the size Box picks, each with its SHA-1, then a commit with the whole file's SHA-1). Smaller files keep the single-request upload. Both new files and new versions of an existing file are supported. The limit is `MAX_UPLOAD_BYTES`, default 2 GB, reported to the UI by `GET /api/status` so the form refuses bigger files before uploading them.

**How the bytes flow**: the browser uploads the file to the backend (with a progress bar); Starlette spools it to a temp file; the backend hashes it (SHA-256, streamed) and then sends it to Box part by part. Memory use stays at about one Box part (a few MB to tens of MB) regardless of file size: a 300 MB commit raised the server's memory by about 26 MB in testing. "Verify now" re-hashes the committed Box version as a stream too.

**Why 20 MB**: Box refuses upload sessions below 20 MB, caps single uploads at 50 MB, and recommends chunking above 20 MB.

**Why 2 GB by default**: every in-flight commit occupies its full size on the backend's temp disk until it is done. The limit is a setting so it can be raised to whatever the host's disk and CalSol's Box plan allow (Box's own per-file limit depends on the plan).

**Considered**: having the browser upload straight to Box (no bytes through our server). Rejected for the same reason as in #13: the frontend never talks to Box, and it would need Box credentials or upload URLs in the browser. It is the escape hatch if relaying uploads becomes the bottleneck.

**Known limits**: the upload is fully received before the size check runs, so an over-limit file sent around the UI (e.g. with curl) still costs its upload time and temp disk before the 413. A failed or abandoned Box upload session is aborted; Box expires any that slip through after a day.

**Status**: Active (2026-10-21). Tested against a faked Box only; see `docs/HANDOFF.md`.

---

## 15. Deployment setup: keys in the environment, everything else on a setup page

**Decision**: A deployment needs only its keys as environment variables: `BOX_CLIENT_ID`, `BOX_CLIENT_SECRET`, `SESSION_SECRET` (generated by `python -m scripts.doctor --init`, or by Render), and `XRPL_MAINNET_WALLET_SEED` for mainnet. Everything else is done on a setup page in the app (`/setup`): connect the backend's Box account (the same one-time OAuth authorization `scripts/box_oauth_setup.py` does, but in the browser, so it works the same on a deployment), choose or create the Dashboard root folder, create a vehicle's folder layout, and generate a faucet-funded testnet wallet. `python -m scripts.doctor` prints the same checklist from the terminal.

**Where choices live**: in a `setup_values` table. The matching environment variable (`BOX_DASHBOARD_ROOT_FOLDER_ID`, `XRPL_TESTNET_WALLET_SEED`) always wins when set, so a deployment can still be pinned entirely in configuration. A generated *testnet* seed is stored there because test XRP is worthless; a mainnet seed never is (#6).

**Who can use it**: the page is unlocked by a setup code derived from `SESSION_SECRET` (HMAC), printed in the server log at startup and by `doctor`. Only someone who can read the server's settings or logs can change what CDX acts as. The code is stable across restarts and server processes, so it's no extra secret to manage. Engineer login does *not* grant setup access: any CalSol member can log in, but changing the Box connection or root folder changes what everyone's commits write to.

**Box access scoping (#11)**: choosing the root folder needs to browse folders before a root exists, so `BoxService.browse_for_setup` is the one deliberately unscoped lookup, reachable only behind the setup code. Everything else still rejects IDs outside the root.

**Considered**: a CLI-only wizard (smaller, but a deployment would still need someone to run it from a laptop against the production database, the old `box_oauth_setup` step), and a separate admin password setting (one more secret to manage, for no gain over deriving it from `SESSION_SECRET`).

**Status**: Active (2026-12-03). Tested against faked Box and XRPL only; see `docs/HANDOFF.md`.

