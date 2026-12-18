# Plan: Where Is My Stuff? v1

**Status:** Phase 2 example/QR proof-of-concept completed early by user request; application model and integration remain pending.

**Current state:** Ten checked-in examples and QR images are generated and statically verified against the provisional schema. The application-level example test and remaining Phase 2 work are pending; complete Phase 0 before normal implementation continues.

## Overview

Ship a self-hosted home inventory that lets people catalogue possessions, find them by their current physical location, and print labels that open their inventory records on GitHub. Git and human-readable Markdown are the authoritative inventory; the Python REST API manages it, and the browser UI is a client of that API.

## Scope

- **In v1:** The full [initial draft](../archive/planning/initial%20plan.md) except explicitly deferred features. This includes nested inventory, search, attachments, custom fields and reusable templates, purchase and warranty data, maintenance history, reports and exports, QR codes and printable labels, local user and role management, and GitHub synchronization.
- **Operating model:** One active public or private GitHub repository and one WIMS writer per instance. WIMS is the only supported inventory writer. If the remote branch changes outside WIMS, stop writes and publication once detected; do not import or merge the change.
- **User journey:** Configure a repository, sign in, create root containers, add and move items, find an item, publish it, and print a label. A person scanning that label needs GitHub access for a private repository and does not need a WIMS account.
- **Not in v1:** Multiple active repositories per instance, cross-repository moves, direct GitHub editing/import, automatic conflict resolution, maintenance reminders, a visual label designer, or an app-hosted QR redirect or reader portal.
- **Affected areas:** Python modules under `src/`, a decoupled browser UI, REST API for browser and third-party clients, deployment inventory submodule, local account configuration, checked-in examples, tests, Compose, GitHub Actions, and GitHub Pages documentation.

## Current Context

- The [initial draft](../archive/planning/initial%20plan.md) defines the inventory, Git layout, QR behavior, and feature list. Its search example ends mid-line and its referenced API-first section is absent; the contracts below cover those gaps.
- [README.md](../README.md) is a stub and [env.example](../env.example) is empty. There is no application entrypoint, dependency manifest, source tree, test suite, or Compose file yet.
- In every phase that introduces or changes an environment variable, update [env.example](../env.example) in the same change. Explain its purpose and document the actual default, or mark it required with no default. Use placeholders, not real secrets.
- [scripts/run_tests.py](../scripts/run_tests.py) is an example from another project and imports modules that do not exist here. Replace its internals with a WIMS runner; do not carry over trading dependencies or settings.
- [AGENTS.md](../AGENTS.md) has useful testing and coding rules alongside inherited Stock Dashboard references. [AGENT_APP_SPECIFIC.md](../AGENT_APP_SPECIFIC.md) is a placeholder, and the referenced skill router and test runbook are absent. Phase 0 resolves or records the applicable gaps without treating inherited app behavior as a WIMS requirement.
- The existing [GitHub Pages source](../docs/github-pages/) is sparse. Treat `docs/github-pages/` as the canonical source for user and operator documentation and publish it as the project GitHub Pages site; retain `README.md` as a short repository landing page linking to the site. Planning and agent-only instructions are not published as user documentation.

## Architecture Decisions

These are the implementation defaults for this plan. Phase 0 records the exact public contracts before code depends on them.

| Area | v1 decision |
| --- | --- |
| Runtime and API | Python in `.venv`, a Flask app factory, and `run.py` as the entrypoint. Versioned REST endpoints under `/api/v1` use typed models, explicit errors, and bounded list responses. Browser and third-party clients use the same API. Publish a machine-readable OpenAPI contract and rendered reference on GitHub Pages, including non-browser authentication, authorization, errors, and examples. |
| Frontend | A lightweight browser UI using HTML/CSS and JavaScript modules. Serve it on the same origin by default for simpler session handling, but keep it independently developed against the REST contract. It never writes Markdown or accesses Git directly. |
| Inventory authority | One inventory repository checked out as a Git submodule in an operator-owned deployment repository, separate from the distributed WIMS source repository. This keeps private inventory URLs and gitlinks out of the application source. Within the inventory use a short, stable Markdown path such as `<inventory_root>/e/<id>.md` and relative links to media in `<inventory_root>/e/<id>/`. Inventory commits and history live in the submodule repository; the parent gitlink is a setup pin, not live inventory state or a backup. |
| Identity and hierarchy | Permanent globally unique IDs, multiple root containers, and only containers as parents. Items always have a parent. Parent IDs are canonical; locators, contents, counts, and indexes are derived. A move changes the moved entity's parent and refreshes affected rendered views without changing descendant IDs or file paths. |
| Mutations | Yes: API creates, edits, moves, attachment changes, and deletes write to the inventory submodule and commit there. One instance owns the submodule checkout on its configured inventory branch. Serialize writes and validate the prospective snapshot before committing entity and derived-file changes. WIMS never stages, commits, or pushes the parent repository; it never resets the inventory branch to the parent's pin. A rejected operation must not leave a partial commit or advertise a new snapshot. |
| App state and search | No SQL, separate inventory index, or `out/inventory/` cache. Read entity trees and Markdown blobs directly from the submodule's local object store, pinned to its branch tip at request start. This includes WIMS commits not yet pushed and requires no GitHub request for search. Keep accounts and roles in a protected, atomically written JSON file outside inventory Git and retain signed browser sessions with rotation and CSRF protection. Keep one application process per instance in v1. |
| Publication | Local commits can be pending publication if GitHub is unreachable. Admin-triggered sync verifies the expected repository identity, visibility, and remote branch state. Only publish expected forward updates. Never merge, overwrite, or silently adopt an unexpected remote change. |
| QR destination | Minimize the UTF-8 byte length of the direct GitHub `blob` URL: use the compact production path, short stable identifiers that meet uniqueness requirements, and omit display names, locators, query strings, and fragments. Prefer a short repository name and branch for new deployments; preserve direct GitHub access for both visibility modes without redirectors. Distinguish saved from published records; URL coordinate changes require relabeling. Checked-in examples retain their own direct `examples/inventory/` targets. |
| Privacy | WIMS sessions and roles protect the app. GitHub permissions protect QR-linked documents. Require an explicit acknowledgement before publishing a public inventory, block publication when visibility cannot be verified or does not match, and keep credential material out of URLs, inventory files, and logs. |
| Examples | Check in exactly ten synthetic entity records (a realistic mix of Containers and Items) under `examples/inventory/`, with all applicable fields populated, entity Markdown, representative media/documents, and QR images. Keep the records safe to publish; examples are fixtures, not a production seed or default inventory. Generate QR codes for this repository's committed examples paths. |
| Documentation | Write user-facing and operator documentation in `docs/github-pages/` as the source for the GitHub Pages site. Choose the simplest compatible Pages build/deploy approach during Phase 0, and link to it from the concise root README. |
| Deletion | Confirm destructive actions. Delete an item or empty container; reject deleting a non-empty container until its children are moved or removed. Explain that deletion breaks the current QR destination after publication and does not erase Git history. |

### Public surfaces to specify in Phase 0

- **Inventory:** list, create, read, update, move, delete, tree, immediate contents, locators, container types, tags and categories.
- **Finding and enrichment:** search, filter options, attachment list/upload/download/remove, custom field values, reusable templates, purchase and warranty fields, maintenance entries, and valuation. Search reads the inventory submodule's committed snapshot; no database or GitHub code-search dependency.
- **Output and operation:** QR image, label preview and output, reports and exports, sign-in/sign-out/session, accounts and roles, sanitized repository configuration and status, and synchronization. Repository settings originate in deployment configuration; the API does not expose credentials or let a browser repoint existing labels.

## Task Overview

All phases and tasks start at `[ ]`. Before starting, update the matching phase and task to `[.]`; keep partial or blocked tasks active with a reason. Use `[x]` only after the outcome and its verification pass, record the command or evidence, and update the overview, phase checklists, and status together. Close a phase only after its exit gate passes.

- [ ] Phase 0: Adapt project cleanup guidance, audit the starter repository, and settle v1 contracts.
- [ ] Phase 1: Bootstrap the runtime, REST boundary, and isolated test runner.
- [.] Phase 2: Set up the inventory submodule and persist the inventory model in Git. Example/QR subset started early at the user's request; model and submodule implementation remain pending.
- [ ] Phase 3: Deliver authenticated inventory management in the browser.
- [ ] Phase 4: Add photographs, documents, and external references.
- [ ] Phase 5: Search committed inventory directly in the Git submodule.
- [ ] Phase 6: Publish safely to GitHub and generate permanent QR codes.
- [ ] Phase 7: Add templates, financial records, and maintenance history.
- [ ] Phase 8: Print single labels and bulk label sheets.
- [ ] Phase 9: Generate inventory reports and exports.
- [ ] Phase 10: Package the app, document operations, and wire up CI.
- [ ] Phase 11: Verify the integrated release and hand it off.

Phases are listed in build order. The core dependency chain is audit -> runtime -> inventory submodule, Git model, and checked-in examples -> authenticated inventory -> media and direct Git search -> GitHub publication -> labels. Structured metadata extends search and supports reports. GitHub Pages documentation is updated as contracts stabilize and published in Phase 10. Phase 11 depends on all earlier gates.

## Phase 0 - Adapt Project Guidance, Audit the Starter, and Settle Contracts

Before using the [code-cleanup skill](../.github/skills/code-cleanup/SKILL.md), remove inherited project-specific procedures while keeping the skill reusable. Put WIMS-specific locations and validation commands in [AGENTS.md](../AGENTS.md), then use the revised skill for the audit. Preserve the archived initial draft and unrelated work.

### Tasks

- [ ] Make `.github/skills/code-cleanup/SKILL.md` portable before invoking it. Remove inherited domain procedures and hard-coded module, doc, and test locations; read project-specific guidance from `AGENTS.md` instead. Keep behavior-preserving and typed-code guidance.
- [ ] Document WIMS-specific source, examples, docs and test locations and validation commands in `AGENTS.md`. List available repository skills by name, purpose, and path.
- [ ] Following the adapted cleanup skill, inventory starter files, dependencies, and test targets. Record what can be reused, what is example-only, and what is missing; reconcile inherited guidance that would misdirect WIMS work.
- [ ] Record the Python baseline and module layout. Freeze the inventory schema, ID and file naming, invariants, deletion rules, safe upload and label limits, and canonical environment keys. State which data is tracked versus local.
- [ ] Define the OpenAPI contract and verification strategy: routes, request/response and error schemas, browser and non-browser authentication, and permission matrix. Record sync state transitions for an empty initial branch or unknown push outcome.
- [ ] Define submodule provisioning, the configured branch and path, detached-HEAD handling, and parent pin ownership. Specify pinned local tree/blob reads and a representative search benchmark.
- [ ] Specify the local account JSON schema, atomic update and recovery behavior, session lifetime/security, persistent location, and backup/restore procedure. Do not introduce SQL or a database server.
- [ ] Freeze the compact, permanent production QR path and ID format. Set a URL byte budget for representative repository coordinates and compare it with the original nested path. Define the ten examples and preserve their separate `examples/inventory/` QR targets. Preliminary example measurement: 84-byte compact URL versus 96-byte initial-draft nested URL; production ID and URL budget remain to be finalized.
- [ ] Select the GitHub Pages source/build configuration; place user/operator documentation in `docs/github-pages/`, map each v1 feature to a doc page, phase, and test or manual check, and define link/local preview validation.

### Acceptance and Exit Criteria

- [ ] The data, auth, UI, Git submodule, examples, and documentation boundaries have one documented contract each; no missing draft section or Stock Dashboard reference is required to interpret the work.
- [ ] The cleanup skill is portable before use; `AGENTS.md` lists available skills and WIMS paths. GitHub Pages, the OpenAPI reference, and all ten example entities have documented contracts.
- [ ] Team can identify focused test targets per phase. If there are still no tests at this point, record the absence rather than marking any application baseline green.

### Verification

- [ ] Run `git --no-pager status --short` and `git --no-pager ls-files` to establish the starter baseline. Run `git --no-pager diff --check` on the audit changes and review the contract decisions against the initial draft.

**Likely files:** `.github/skills/code-cleanup/SKILL.md`, `AGENTS.md`, `docs/github-pages/`, `AGENT_APP_SPECIFIC.md`, this plan.

## Phase 1 - Bootstrap Runtime, REST, and Testing

### Tasks

- [ ] Add a `requirements.txt` for runtime and test dependencies and an app factory with configuration validation and logging. `run.py` starts on loopback by default; a health route responds without authentication and reveals no machine, credential, or inventory details.
- [ ] Add a common REST error shape and error-path tests. Invalid config and failed operations are visible; error bodies and logs omit secrets and internal file paths.
- [ ] Start the machine-readable OpenAPI spec with health and shared schemas. Require each API phase to update it and validate representative requests and responses against it.
- [ ] Replace the sample runner with a WIMS runner supporting backend selectors, UI selectors, and the combined suite. Isolate browser runs with loopback, a fresh port, synthetic app data, and no operator configuration or GitHub credentials; propagate failures and clean up runner-owned processes.
- [ ] Serve the initial responsive browser shell and test health/startup against it using Playwright. CI plumbing waits until Phase 10.

### Acceptance and Exit Criteria

- [ ] A new checkout can install documented dependencies with `python -m pip install -r requirements.txt` in `.venv`, start the app, and exercise an API response and a browser page. Missing or invalid settings fail with actionable diagnostics.
- [ ] Both focused runner modes pass and cannot read or modify an operator's inventory.

### Verification

- [ ] `python scripts/run_tests.py --backend tests/pytests/test_app_startup.py tests/pytests/test_test_runner.py`
- [ ] `python scripts/run_tests.py --ui tests/UI/test_ui_startup.py`

**Likely files:** `requirements.txt`, `run.py`, `src/app/`, `src/web/`, `scripts/run_tests.py`, `tests/`, `docs/github-pages/`.

## Phase 2 - Set Up the Inventory Submodule and Persist Markdown in Git

### Tasks

- [ ] Implement typed Item and Container records with permanent IDs, timestamps, tags, category, descriptive metadata, and a reusable container-type catalogue with custom values. Validate folder/ID agreement and front matter when reading inventory.
- [ ] Implement parent validation, child lists/counts, locators, and moves. Reject missing parents, item parents, item roots, self-parenting, and ancestor cycles. Mobility describes a container; it does not restrict subtree moves.
- [ ] Read and render deterministic entity Markdown, relative contents links, and the repository landing page. Derive location and contents instead of storing duplicate authoritative values in front matter.
- [ ] Render the containers, items, categories, and tags indexes. Verify that moves and renames refresh every affected locator, current/former parent page, and index link, not just the edited entity's page.
- [ ] Document operator initialization of the deployment submodule and checkout of the configured inventory branch. Validate the submodule, repository identity and branch at startup. Fail explicitly on an uninitialized submodule, detached HEAD, wrong branch, or unexpectedly dirty inventory tree; never run an implicit submodule update or reset.
- [ ] Implement the pinned local tree/blob reader and commit boundary. Cover rejected operations, commit failure, and restart/reload. Keep private repository credentials server-side; Phase 6 adds visibility verification and safe publication.
- [x] Add ten synthetic, fully populated example entities (4 Containers, 6 Items) under `examples/inventory/`, with linked illustrations/documents and GitHub `main` QR targets. Verified each record and QR target on 2026-12-18; this is a standalone proof using the provisional schema, not final model integration.
- [ ] Add application-level pytest coverage for the ten records, hierarchy, links, and QR targets when the canonical schema/model and test runner exist. The static proof-of-concept is not a replacement for this test.

### Acceptance and Exit Criteria

- [ ] In a local Git fixture with two roots and nested containers, a subtree move changes descendant locators but does not rename their files or IDs. Git diffs include the required generated views and no unrelated files.
- [ ] Invalid state is rejected before use. A failed operation does not appear in the API snapshot or leave a successful inventory commit.
- [x] The repository contains ten complete synthetic example entities. A static validation on 2026-12-18 verified all records, parent links, media/document paths, and all ten decoded QR payloads point to the corresponding Markdown file under `examples/inventory/` on `main`; the application-level pytest remains pending.
- [ ] A test deployment submodule reads a pinned snapshot while offline, including commits ahead of its remote and the parent pin. New inventory commits appear only in the submodule and survive restart; the parent index and gitlink are unchanged by WIMS.

### Verification

- [ ] `python scripts/run_tests.py --backend tests/pytests/test_inventory_model.py tests/pytests/test_inventory_markdown.py tests/pytests/test_inventory_git.py`
- [ ] `python scripts/run_tests.py --backend tests/pytests/test_repository_snapshot.py`
- [x] Temporary local validator generated and decoded all ten 320×320 PNG QR codes; each URL is 84 bytes and QR version 5/M. The validator and npm tooling were disposable under `out/` and are removed after the check.
- [ ] `python scripts/run_tests.py --backend tests/pytests/test_inventory_examples.py` (add and run once the application model and runner exist).

**Likely files:** `env.example`, `src/inventory/`, `src/repository/`, `examples/inventory/`, `tests/pytests/`, `docs/github-pages/`.

## Phase 3 - Deliver Authenticated Inventory Management

### Tasks

- [ ] Add local account bootstrap and sign-in/sign-out with password hashing, safe sessions, request protection for writes, and no default credentials. Keep account state outside the inventory checkout.
- [ ] Implement the non-browser authentication mechanism defined in Phase 0. Exercise direct API calls without a browser session, document the flow and permissions in OpenAPI, and test that external clients cannot bypass the same authorization checks.
- [ ] Enforce permissions at the API boundary: viewers read inventory and allowed outputs; editors maintain inventory; administrators manage users, roles, and repository operations. Prevent removal or demotion of the last administrator.
- [ ] Expose entity create/read/update/move/delete, tree, contents, tag/category options, and custom container types. Return explicit validation, not-found, permission, and conflict errors; the API is the only browser write path.
- [ ] Build login, inventory home, entity detail, create/edit, move, and delete screens. Provide breadcrumbs, immediate contents, counts, and readable loading, empty, unauthorized, and failure states.
- [ ] Add the administrator's user and role screen with an account list, status, and permission errors. Test server-side enforcement independently of which buttons are visible.

### Acceptance and Exit Criteria

- [ ] A signed-in editor can create nested inventory, navigate it, move it and see the new locator after reload. Viewers cannot write, unauthenticated callers cannot read inventory, and non-empty containers cannot be deleted.
- [ ] Administrative actions work only for administrators. Third-party clients can authenticate and call documented endpoints; invalid credentials and disallowed actions are rejected. Users and roles are absent from inventory Git history.

### Verification

- [ ] `python scripts/run_tests.py --backend tests/pytests/test_auth.py tests/pytests/test_entities_api.py`
- [ ] `python scripts/run_tests.py --ui tests/UI/test_ui_inventory.py tests/UI/test_ui_accounts.py`

**Likely files:** `src/auth/`, `src/api/`, `src/web/`, `tests/`, `docs/github-pages/`.

## Phase 4 - Add Photos, Documents, and External References

### Tasks

- [ ] Add authorized photo and document upload, list, download, and removal. Validate names, types, and size before committing; keep files in the entity's own `photos/` or `documents/` directory and serve them only through authorized app routes.
- [ ] Render relative media links in GitHub Markdown and provide a safe thumbnail for supported photographs. Store external URLs as links, not fetched content. Remove stale links in the same commit that removes an attachment.
- [ ] Add a photo gallery, document list, and link editing to the detail UI. Keep existing data visible if an upload fails and show the reason.

### Acceptance and Exit Criteria

- [ ] An editor can add and remove a photo and a document; authenticated readers see working previews/downloads and GitHub Markdown has portable relative links.
- [ ] Invalid or unauthorized uploads are rejected before changing files or Git history. Deleted attachments are not served from the current snapshot.

### Verification

- [ ] `python scripts/run_tests.py --backend tests/pytests/test_attachments.py`
- [ ] `python scripts/run_tests.py --ui tests/UI/test_ui_attachments.py`

**Likely files:** `src/inventory/`, `src/api/`, `src/web/`, `tests/`, `docs/github-pages/`.

## Phase 5 - Search the Git Submodule Directly

### Tasks

- [ ] Pin the local submodule branch commit once per search and batch tree/blob reads. Derive search fields and hierarchical locators from committed Markdown without creating a separate index or disk cache.
- [ ] Expose ranked search with stable pagination and filters for entity type, container, category, and tags. Search names, descriptions, Markdown/notes, tags, category, manufacturer, model, serial number, derived locators, attachment filenames, and external references; add custom-field values in Phase 7. Return an ID, name, optional thumbnail, type, category, tags, locator, parent, and match excerpt. Render snippets safely as text.
- [ ] Use the new commit on searches started after a successful local write. Do not fetch or switch to unexpected remote commits in search; preserve the sync conflict policy. Report unreadable snapshots explicitly. Benchmark cold and repeated searches on a representative inventory against the Phase 0 budget before considering any additional indexing.
- [ ] Put global search on every authenticated page. Results link to an entity or its parent and provide empty, loading, filtered, and failed states.

### Acceptance and Exit Criteria

- [ ] Search finds an item by name, current locator, or attachment filename. In a fixture where only the locator contains the old parent name, moving the item removes that match and makes the new parent name match.
- [ ] Search works after restart and while offline, includes unpublished local commits, and creates no separate inventory cache. Record latency and working memory for the representative fixture.
- [ ] Each response uses one snapshot, even during a concurrent commit. The next search sees a successful write, correct filters, and stable ordering within its snapshot. A failed read returns an explicit error.

### Verification

- [ ] `python scripts/run_tests.py --backend tests/pytests/test_search.py tests/pytests/test_repository_snapshot.py`
- [ ] `python scripts/run_tests.py --ui tests/UI/test_ui_search.py`

**Likely files:** `src/search/`, `src/repository/`, `src/api/`, `src/web/`, `tests/`, `docs/github-pages/`.

## Phase 6 - Publish to GitHub and Generate Permanent QR Codes

### Tasks

- [ ] Validate owner, repository, branch, inventory root, configured submodule path, and expected visibility. Document one canonical environment example for both visibility modes. Verify actual visibility with GitHub without putting credentials in a URL or diagnostics.
- [ ] Publish only the configured submodule branch, never the deployment repository. Track the acknowledged inventory remote tip and local pending commits. Reconcile a lost push response only when the observed tip matches a durably recorded WIMS publish attempt.
- [ ] Add admin-triggered status and sync. Check the expected remote tip, require a fast-forward update that cannot overwrite a concurrent change, and block writes/pushes on unexpected remote changes. Network failures keep local commits pending; resolution is documented for operators, not implemented as an automatic merge, rebase, or overwrite.
- [ ] Generate the shortest supported direct GitHub URL for the chosen production layout and encode it in `qr.png` for every entity. Link it from Markdown and the app. Add a privacy warning and publish acknowledgement for public repositories; distinguish unpublished destinations.
- [ ] Add the admin repository screen with sanitized configuration, visibility, pending work, last successful publication, errors, and the sync control. Show repository change/relabel warnings wherever the publication namespace is configured or inspected.

### Acceptance and Exit Criteria

- [ ] A synthetic remote receives the exact Git tree created by WIMS. A conflicting remote update leaves both histories intact and reports the blocked state; a transient failure does not lose local commits.
- [ ] Both visibility modes encode the same kind of direct GitHub URL with no credentials. Renaming or moving an entity keeps the decoded URL identical. A public/private mismatch or unverified visibility blocks publication.
- [ ] Measure decoded URL bytes against the Phase 0 budget and the original nested path for identical repository coordinates. Check that the shorter URL identifies the right Markdown file without query strings, fragments, or redirects introduced by WIMS.

### Verification

- [ ] `python scripts/run_tests.py --backend tests/pytests/test_repository_config.py tests/pytests/test_repository_sync.py tests/pytests/test_qr.py`
- [ ] `python scripts/run_tests.py --ui tests/UI/test_ui_repository.py`
- [ ] Use local bare remotes and a stubbed visibility check in automated tests. Verify real GitHub public/private access later in Phase 11 with disposable repositories.

**Likely files:** `env.example`, `src/repository/`, `src/qr/`, `src/api/`, `src/web/`, `tests/`, `docs/github-pages/`.

## Phase 7 - Add Structured Fields, Valuation, and Maintenance

### Tasks

- [ ] Add typed custom fields and reusable templates for entities. Persist templates in inventory Git, not as a third entity type. Creating from a template supplies its fields; later template edits do not silently rewrite existing entities.
- [ ] Add shared purchase and warranty fields: purchase date and price/currency, supplier, estimated and replacement values, warranty expiry, and links to invoices or warranty documents. Support condition and serial number as in the draft.
- [ ] Calculate room/container and inventory totals over the selected subtree. Count each entity once and group by currency using decimal arithmetic; show missing values distinctly and do not invent conversion rates.
- [ ] Add maintenance entries with date, type, description, and optional cost/currency. Show service history on the entity page. Do not add reminders.
- [ ] Complete forms and detail sections for template use/management, metadata, valuations, and maintenance. Extend Markdown round trips and search to include custom field values without reassigning IDs or invalidating QR URLs.
- [ ] Complete the ten checked-in example entities with representative custom fields, purchase/warranty data, and maintenance history where applicable. Keep all data synthetic and preserve their IDs and examples-path QR destinations.

### Acceptance and Exit Criteria

- [ ] A template-created item retains its fields after reload and is searchable by an entered custom value. Changing a template leaves that item unchanged.
- [ ] A multi-currency fixture reports precise per-currency totals without double-counting. Warranty and maintenance entries survive a fresh inventory clone and are visible in the UI.
- [ ] All ten examples remain valid and fully populated for the completed v1 schema; tests confirm their QR payloads still target the checked-in examples, not the configured user inventory.

### Verification

- [ ] `python scripts/run_tests.py --backend tests/pytests/test_templates.py tests/pytests/test_inventory_finance.py tests/pytests/test_maintenance.py tests/pytests/test_search.py tests/pytests/test_inventory_examples.py`
- [ ] `python scripts/run_tests.py --ui tests/UI/test_ui_inventory_details.py`

**Likely files:** `src/inventory/`, `src/search/`, `src/api/`, `src/web/`, `tests/`, `docs/github-pages/`.

## Phase 8 - Print QR Labels

### Tasks

- [ ] Render a printable label for an item or container with the QR code, name, ID, category, and locator. The QR URL stays permanent; label text describes the location at print time.
- [ ] Add single-label and bulk layouts, A4 sheets, custom label dimensions, and PDF/PNG downloads. Reject unsupported dimensions or selections with clear errors instead of producing clipped or empty output.
- [ ] Add preview, selection, and download controls to the browser. Warn before printing labels with unpublished targets; browser code never constructs a different QR destination.

### Acceptance and Exit Criteria

- [ ] Single and multi-page outputs have correct label counts and physical page/label dimensions, with no overlapping or clipped QR codes. Both PDF and PNG are usable for their documented layouts.
- [ ] Decoding a representative printed output yields the canonical entity URL. The manual release check verifies scan and print scale on actual paper.

### Verification

- [ ] `python scripts/run_tests.py --backend tests/pytests/test_labels.py`
- [ ] `python scripts/run_tests.py --ui tests/UI/test_ui_labels.py`

**Likely files:** `src/qr/`, `src/api/`, `src/web/`, `tests/`, `docs/github-pages/`.

## Phase 9 - Generate Reports and Exports

### Tasks

- [ ] Define report datasets for full inventory, container contents, category, tag, purchase totals, warranty overview, and maintenance overview. Reuse snapshot queries and valuation logic; do not query or change Git from the frontend.
- [ ] Render Markdown, CSV, JSON, and PDF from the same authorized dataset. Apply the repository's CSV delimiter and decimal conventions; preserve stable headings, encoding, explicit currencies, and safe text handling.
- [ ] Add report selection, filters, preview, and download to the browser. Document that exports are for sharing and interoperability, not backup, and that downloaded reports can contain private information.

### Acceptance and Exit Criteria

- [ ] All four formats reflect the same fixture selection and totals. Empty and invalid selections are distinguishable; report filters never include records outside the chosen scope.
- [ ] Report generation respects app permissions, writes no inventory commit, and can be verified without a live GitHub repository.

### Verification

- [ ] `python scripts/run_tests.py --backend tests/pytests/test_reports.py`
- [ ] `python scripts/run_tests.py --ui tests/UI/test_ui_reports.py`

**Likely files:** `src/reports/`, `src/api/`, `src/web/`, `tests/`, `docs/github-pages/`.

## Phase 10 - Package, Document, and Wire Up CI

### Tasks

- [ ] Add the container build and `docker/docker-compose.yml`. Persist the deployment checkout including the submodule worktree and its referenced Git metadata (commonly under the parent's `.git/modules/`), plus the local account JSON file. Preserve their relative paths across mounts. Run with minimal privileges and keep the default deployment on loopback.
- [ ] Keep the root README as a concise repository landing page with the product description, directory map, and link to GitHub Pages. Put full local and Docker quick-start commands and all user/operator instructions on the Pages site. Update the environment example with each variable's purpose, required conditions, and defaults; keep all examples free of credentials.
- [ ] Write the complete user and operator documentation in `docs/github-pages/`: first administrator, inventory submodule provisioning, public/private behavior, branch and URL stability, and restore. Explain that ordinary submodule updates can check out the parent pin; do not run them against the active inventory. Document advancing the pin deliberately, protecting unpublished commits and backing up the account JSON file. Publish the OpenAPI spec and a direct-call example.
- [ ] Configure the selected GitHub Pages build/deploy workflow for `docs/github-pages/`, verify relative/internal links and a local site build, and document the Pages URL in the README. Do not duplicate full operator documentation in README.
- [ ] Add GitHub Actions validation for pushes and pull requests using the same combined runner and isolated fixtures, with Chromium available. Set the test job up as a merge gate where branch settings allow. Configure CI here; do not trigger remote CI as an ad-hoc check.

### Acceptance and Exit Criteria

- [ ] A tester can follow the GitHub Pages documentation to a usable app locally and in Compose, and call a documented API endpoint without a browser. Container recreation retains inventory branch history, unpublished commits, and accounts.
- [ ] The Pages site builds from `docs/github-pages/`, internal links work, and the root README links to it. CI configuration names canonical commands and uses no live inventory repository or publishing credentials; workflow syntax and local smoke are checked before the final suite.

### Verification

- [ ] With the documented test-only configuration, run `docker compose -f docker/docker-compose.yml config --quiet`.
- [ ] With disposable state and a dedicated Compose project name, run `docker compose -f docker/docker-compose.yml -p wims-smoke up --build -d`, check health and sign-in, and create a fixture entity. Recreate the service and verify persistence, then run `docker compose -f docker/docker-compose.yml -p wims-smoke down`. Do not mount an operator inventory.
- [ ] `python scripts/run_tests.py --backend tests/pytests/test_app_startup.py tests/pytests/test_test_runner.py`

**Likely files:** `docker/`, `.github/workflows/`, `README.md`, `env.example`, `docs/github-pages/`.

## Phase 11 - Verify the Release and Hand It Off

### Tasks

- [ ] Run the local integrated inventory smoke: admin setup, editor and viewer permissions, authenticated direct API access, nested inventory, a moved item found by its new locator, attachment access, Git publication status, stable label, and report export.
- [ ] With disposable GitHub fixtures, publish a harmless sample to a public repository and a private repository. Scan printed labels: a signed-out reader opens the public record; an authorized GitHub user opens the private record; an unauthorized user cannot read it. Follow the Markdown links to a child and an attachment. Do not use household data for this check.
- [ ] Provision the submodule in a fresh deployment checkout and restore the published inventory branch. Confirm IDs, files, hierarchy, locators, direct Git search, QR destinations, and report totals agree. Verify recovery of separately backed-up unpublished commits and account state.
- [ ] Run the complete local suite after the implementation phases and targeted release checks are complete. Record exact commands, results, and remaining limitations. Release tagging, commits, or pull requests require explicit approval.

### Acceptance and Exit Criteria

- [ ] The app is usable end to end both locally and via Compose. Both repository visibility modes and the printed physical labels pass the manual smoke.
- [ ] Restore and conflict checks demonstrate no inventory loss. A full green local suite, the runbooks, and reviewable verification evidence exist before calling v1 ready.
- [ ] Update all task markers and record the shipped scope. Only after completion, move the plan to `archive/planning/first-version_ARCHIVED.md` and update its links.

### Verification

- [ ] `python scripts/run_tests.py --ui tests/UI/test_ui_release_smoke.py`
- [ ] `python scripts/run_tests.py`
- [ ] Record public/private scan, fresh-clone recovery, and local/Compose results without including repository credentials or personal inventory.

**Likely files:** `tests/UI/test_ui_release_smoke.py`, operator docs, this plan.

## UI Mockup

```text
Desktop
+--------------------------------------------------------------------------+
| Where Is My Stuff?  [ Search all inventory... ]  Sync: 2 pending  Account |
+---------------------+----------------------------------------------------+
| Inventory           | Home / Garage / Shelving A / Box 001               |
| > Home              | Bosch Drill                  [Edit] [Move] [Label] |
|   > Garage          | Locator: Home > Garage > Shelving A > Box 001      |
|     > Shelving A    | [Photo]  Power Tools    #cordless                  |
| > Car               | Details | Photos & Docs | Purchase | Maintenance |
| [+ New]             | GitHub record: Not yet published                   |
+---------------------+----------------------------------------------------+
| Search: [bosch]  Type [All] Category [All] Tag [All] Container [All]      |
| [thumb] Bosch Drill  Item | Home > Garage > Shelving A > Box 001          |
+--------------------------------------------------------------------------+

Mobile: search stays at the top; inventory tree opens in a drawer; detail,
contents, and media stack vertically. Keep the full locator readable and
put secondary actions in a keyboard-accessible menu.
```

- **Inventory home and entity detail:** Multiple roots; empty inventory offers a first-container action. Container pages show children; item pages do not. Detail distinguishes failed save, local changes pending publication, and confirmed publish.
- **Search:** Keep query and filters visible; distinguish no results, loading, and Git snapshot read failure. Include a parent link and useful match text alongside the locator.
- **Labels and reports:** Preview selection or page layout before download; distinguish validation errors from empty selections.
- **Administration:** Separate account management from repository setup/status. Show read-only conflict state with next steps and make public publication explicit.

## Risks and Mitigations

| Risk | Mitigation |
| --- | --- |
| Stable QR path but stale location text | Test rename and subtree moves against locators, parent contents, indexes, search, and decoded QR. Treat printed locator text as a snapshot. |
| Public disclosure, including data left in Git history | Verify visibility, require acknowledgement, recommend a private repository for household use, and explain what deletion cannot remove. |
| Concurrent remote update or uncertain publish result | Validate the expected tip, preserve local commits, block on unexpected changes, and make retries safe without overwriting the remote. |
| Parent gitlink or detached HEAD replaces the working inventory branch | Validate the branch at startup, never auto-update the submodule from its parent pin, and verify recovery with unpublished commits ahead of that pin. |
| Direct Git search gets slow as inventory grows | Batch local tree/blob reads and measure search latency and memory against the Phase 0 budget; do not introduce a cache without benchmark evidence. |
| Local account JSON is corrupted or lost | Validate on load, write atomically, fail explicitly instead of creating default credentials, and document a separate protected backup/restore procedure. |
| Local app roles confused with GitHub permissions | Test app and GitHub access separately. Explain that a QR code conveys a URL, not permission. |
| Large media or bad label layouts make output unusable | Set upload and batch limits, test related-file cleanup and generated dimensions, and include a physical print check. |

## Validation Plan

- Phase 1 documents `.venv` creation and installs declared dependencies with `python -m pip install -r requirements.txt` and `python -m playwright install chromium`. Run subsequent phase commands from the repository root with `.venv` active (`source .venv/bin/activate`). The commands and selectors above are targets to create, not tests already present.
- Use pytest in `tests/pytests/` and Playwright in `tests/UI/`. Use the [typed-code-generation skill](../.github/skills/typed-code-generation/SKILL.md) before writing Python in either tree and the [bug-fix skill](../.github/skills/bug-fix/SKILL.md) for any regressions found.
- Use synthetic inventory under runner-owned paths, a local bare Git remote, and stubbed visibility for automated coverage. Only the explicit release smoke uses real disposable GitHub repositories.
- User/operator documentation is authored in `docs/github-pages/`; validate internal links and the selected Pages build locally before enabling deployment.
- At each phase gate, verify new or changed environment variables are documented with correct defaults or required status in `env.example`. For API phases, validate the OpenAPI spec and check changed request/response behavior against it.
- Run the focused commands and meet the phase exit criteria before starting dependent work. Run the full suite only at final validation, after all implementation phases and the focused release checks.

## Open Questions

- No remaining scope blocker. Phase 0 fixes the exact schema and route names, supported Python baseline, and operational limits before implementation.
- GitHub smoke validation needs disposable public and private repositories and an authorized and unauthorized reader. Arrange this before Phase 11; do not mark the release verified if that check cannot run.
