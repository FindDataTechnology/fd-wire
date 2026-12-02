# Wire (柏讯)

> **Part of the [Wire line (寻数·柏讯)](https://www.finddatatech.cloud/products/wire)** — Wire turns open data into dependable, metered data capabilities for applications and agents.
>
> [English](README.md) · [简体中文](README.zh-CN.md)

<!-- deploy-location -->
> **Deploy manifests are not in this repo.** Cluster manifests have moved to `fd-infra-deploy/all-services/`,
> and Application definitions live in `fd-infra-deploy/argocd/`.
> Rationale and criteria: `openspec/changes/consolidate-deploy-manifests` (2026-11-20).

The **wire-line platform repo** among FindData's five lines (Yizuo / Lex / Wire / Facet / Constellation): a B2B data platform with three faces — public website, customer console, and internal back office. One domain, `wire.finddatatech.cloud`, with three entrances: `/` website, `/console` console, `/mcp` API entry (reverse-proxied to the registry wire entry).

2026-10-04 decision: the wire line upgraded from "deliver one MCP server as a private image" to a B2B self-serve data platform (self-signup → long-lived key → browse the indicator catalogue → build analytics → file data demands, metered and billed end to end). Three founding architecture decisions: [ADR-0001](docs/adr/0001-registry-is-the-wire-facade.md), [ADR-0002](docs/adr/0002-cell-is-the-enterprise.md), [ADR-0003](docs/adr/0003-metering-attribution-is-dual-credential.md).

## What this repo holds today

| Directory | Responsibility | Status |
|---|---|---|
| `web/` | Website + console front end (React 19 + Vite 6 + TS + Tailwind 4 + echarts + i18next bilingual) | **In production** (verified live 2026-11-07: the SPA portal is up at wire.finddatatech.cloud, 131 tsx files including pricing / catalogue / console / share pages; "skeleton" in an earlier line was stale) |
| `api/` | FastAPI service (`fd_wire_api`: billing / admin API starting point) | Skeleton |
| `cell-manager/` | Enterprise cell lifecycle (provision / pause / resume / deprovision, container + SQLite volume, registry registration) | v1 skeleton only |

## Borrowed contracts (not owned here; accessed through explicit contracts)

- **business-mcp**: five-database federated data-reading tools (`rows_returned` metering stamp), `BUSINESS_MCP_URL`
- **Facet registry**: the wire entry — auth, per-call audit, forwarding (ADR-0001), `REGISTRY_URL`
- **sub2api billing surface**: customer accounts held by the platform, balances and settlement, `SUB2API_BASE`
- **DAAS engine** (fd-daas-mcp): runs inside a cell, zero multi-tenancy (ADR-0002), orchestrated by the cell
- **Token gateway**: the AI build loop (token.finddatatech.cloud), `TOKEN_GATEWAY_URL`

Sibling lines and external components are reached only through HTTP contracts with re-pointable env vars — the same discipline as fd-wanxing. Holding it is what allows cross-line interconnection without blocking each other's releases.

## Related

- Governance: the finddata mother repo `openspec/changes/wire-platform-v1/` (specs move into this repo as the code matures)
- Brand and five-line language: `~/finddata/CONTEXT.md`
- Same-pattern reference: `fd-wanxing` (the standalone Constellation repo)

## Document map

`docs/` holds 33 documents in four thematic groups. When unsure which to read, use this table:

**Architecture and domain model**

| Document | One line |
|---|---|
| `docs/adr/` | Three architecture decisions: registry is the wire facade, the cell is the enterprise unit, metering attribution uses dual credentials |
| `docs/cell-postgres-storage.md` | Storage shape and volume layout of an enterprise cell |
| `docs/ontology-versioning.md` | Versioning rules for the indicator ontology |
| `docs/registry-requirements.md` | Capability requirements for the registry (19K, the most complete) |

**Customers and business**

| Document | One line |
|---|---|
| `docs/customer-onboarding-integration.md` | The full path from signup to usable |
| `docs/business-mcp-shared-objects-requirements.md` | Object contract when borrowing business-mcp |
| `docs/service-credentials.md` | Credential conventions and rotation between faces |
| `docs/ESIGN-WIRE-ACTION-AUDIT.md` | E-signature action audit |

**Platform and fleet** (`paas-*` series, 9 documents)

| Document | One line |
|---|---|
| `docs/paas-fleet-orchestration-modes.md` | Fleet orchestration modes and when to use them |
| `docs/paas-fleet-turn-reliability-requirements.md` | Single-turn reliability requirements |
| `docs/paas-fleet-self-heal-execution-requirements.md` | Boundaries of self-heal execution |
| `docs/paas-wire-content-fleet-requirements.md` | Shape of the content fleet |
| `docs/paas-line-credential-renewal-requirements.md` | Line credential rotation |
| `docs/paas-model-upstream-resilience-evidence.md` | Measured evidence of upstream model jitter |
| `docs/paas-domain-action-requirements.md` / `paas-wire-remaining-closeout-requirements.md` / `paas-fleet-post-model-requirements.md` | Domain actions, closeout list, delivery model |

**Operations and release**

| Document | One line |
|---|---|
| `docs/release-with-migrations.md` | Release flow with migrations (must read when changing tables) |
| `docs/provenance-ops.md` | Operating provenance data |
| `docs/publish-facts-to-kernel.md` | Push facts to the ontology kernel |
| `docs/handoff-pack-install-to-zcode.md` | Pack install handoff |
| `docs/registry-tool-snapshot-longterm.md` | Long-term shape of tool snapshots |
| `docs/PERSONAL-CELL-EVAL.md` | Evaluation conclusions for a personal cell |
| `docs/ROADMAP.md` `docs/ROADMAP-v2.md` | Roadmap (v2 is current) |
| `docs/wire-intel-sentiment-fleet-requirements.md` | Intelligence and sentiment fleet |

When adding a document, update this table too — `tools/check_doc_map.py` checks that "everything in the map exists and everything under `docs/` is listed".
