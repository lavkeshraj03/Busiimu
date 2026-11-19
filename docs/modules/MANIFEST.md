# Official module manifest and dependency contract

Date: 19 November 2026. Status: proposed Phase 3 implementation specification under accepted ADR-003. The accompanying schema/examples are review artifacts, not an executable engine.

## Trust and catalogue ownership

The release bundles a reviewed manifest, compiled handlers, configuration/data upgrade adapters and required global schema revisions for each allowlisted (name, version). The registry maps capability/setup identifiers to those compiled handlers. No tenant request can submit a manifest, import path, migration body, archive or download URL. A manifest that is structurally valid but absent from that registry is not installable.

Catalogue construction rejects duplicate module/version pairs, changed content for an existing version, duplicate permissions/capabilities/routes and unsupported schema revisions. Compute a SHA-256 digest of canonical parsed JSON, with sorted keys and compact UTF-8 encoding; reject duplicate JSON keys before canonicalization. A release fingerprint covers the sorted manifest digests, compiled package/adapter checksums, immutable build identifier, supported platform version and registered handler/schema identifiers. Build these facts from trusted release artifacts, not tenant input; a stable handler name alone cannot bind its code. Descriptive catalogue data is global; installation/configuration data is tenant scoped.

## Structural contract

Use [JSON Schema Draft 2020-12](https://json-schema.org/draft/2020-12) with explicit required fields and closed objects. See [manifest.schema.json](manifest.schema.json). The schema's local URN identifies this contract; it is not a network endpoint.

| Field | Meaning |
|---|---|
| manifest_version | Contract version; initially 1 |
| name, version | Stable machine name and package version |
| display_name, description, category, type | Bounded metadata; type must be official |
| compatibility.platform | Constraint against the public platform version, not Python package metadata |
| dependencies, optional_dependencies | Maps of module names to supported version constraints |
| migrations.schema_revisions | Already-deployed, registered global migration identifiers |
| migrations.tenant_steps | Ordered identifiers for compiled, tenant-scoped setup/upgrade handlers |
| capabilities | Compiled registry identifiers and the permission each requires |
| permissions | Module-owned permission definitions and fixed default role grants |
| events, ai_tools | Present but empty in Phase 3; no event dispatcher or AI registration is claimed |
| navigation | Known local organization route, label and required permissions |
| configuration_version, configuration_schema | Versioned, bounded, nonsecret configuration contract |

Parse at most 32 KiB per manifest; reject invalid UTF-8, duplicate keys, non-finite numbers and nesting deeper than 16. A release contains at most 100 modules, 10 versions per module and 200 selected graph edges initially; exceed these bounds by a reviewed limit change, not unbounded resolver work.

The configuration subset supports a closed root object with at most 16 named primitive string/integer/boolean properties. Each field has a type-correct default. Strings have a required maximum length up to 512; integer values and their bounds stay within ±1,000,000. No external references, remote retrieval, regex patterns, arbitrary schema extensions, nested objects or embedded secrets are supported initially. Configuration submission is at most 4 KiB. Apply defaults explicitly during setup, then validate the complete result; [JSON Schema defaults are annotations](https://json-schema.org/understanding-json-schema/reference/annotations), not an instruction to mutate input.

## Version semantics

Use [SemVer 2.0.0](https://semver.org/) precedence, not lexicographic comparison or Python PEP 440. Phase 3 restricts package identifiers to SemVer without build metadata. Stable packages use major.minor.patch; prerelease identifiers must follow SemVer's numeric-leading-zero rules.

Supported constraints are deliberately narrow:

- An exact version, written as =0.1.0 or =0.1.0-dev.
- A bounded stable interval, written as >=0.1.0 <0.2.0, with exactly that operator order and one separating space.

Reject caret, tilde, wildcards, OR, unbounded inequalities, reversed/empty intervals and implicit prerelease matching. Prereleases match only an explicit exact constraint. Syntax permits a bounded candidate string; the semantic validator must parse and enforce this grammar. The public Platform API currently reports 0.1.0-dev; the example uses an exact development constraint. A platform release must deliberately publish its compatibility version and revalidate catalogue compatibility; never derive it by loosely stripping characters from the Python distribution version.

## Semantic validation beyond the schema

All of the following are required in 3A and are not provided by JSON Schema alone:

1. A module cannot depend on itself, declare the same dependency in both maps or reference an unavailable required package/version.
2. Permission/capability identifiers belong to the module-name namespace. A module cannot register platform permissions or another module's IDs. Permission names are unique; capability/navigation permission references must resolve to declared permissions.
3. Default role grants use only Owner/Admin/Member and never assign platform lifecycle management. Re-registering a permission does not broaden grants silently on update: preserve previous grants or require the Owner's reviewed update plan to accept an explicit grant change.
4. Navigation matches a compiled local route. The organization placeholder is filled from validated context; reject external URLs, query/fragment selectors, traversal and unknown routes.
5. Every migration/setup identifier resolves to reviewed release code. Global schema revisions are installed before the package is considered deployable. Tenant steps have an ordered, supported upgrade path; they cannot contain SQL or code from the manifest.
6. Configuration required names exist in properties; defaults satisfy all constraints, minima do not exceed maxima, and the full default object validates and fits the 4-KiB canonical configuration limit. The schema cannot be used to smuggle network references or unsupported keywords.
7. Versions, compatibility constraints and the selected dependency graph satisfy the rules below. Unknown event/AI features are rejected while their arrays are required to be empty.

## Deterministic dependency planning

Resolve against a single immutable release inventory and a snapshot of installed versions/locks. Keep installed dependencies pinned by default. Installing a new package selects the highest compatible stable packaged version that satisfies all required incoming constraints. For an exact prerelease constraint, consider only that exact prerelease. Break equal choices by canonical module name; duplicate identities are already rejected. Deterministic, bounded search is required when the first candidate conflicts with another dependency; do not implement a greedy resolver that falsely reports a solvable graph as impossible. Cap search at 10,000 candidate assignments and return an explicit complexity-limit conflict rather than a partial plan.

Required dependencies become explicit nodes in the installation preview and lockfile. Optional dependencies are never installed automatically. If already installed, include their compatible pinned version as a selected optional edge; an incompatible present optional dependency is a preflight conflict. Missing optional dependencies are allowed. Feature use that actually needs one must check its current activation independently.

Detect cycles over required plus selected optional edges and show a deterministic module-name cycle path. Traverse names in sorted order and produce dependency-before-dependent setup order. On failure, return no executable plan. Synthetic fixtures must cover missing/incompatible versions, a diamond requiring backtracking, self-dependencies, two/three-node cycles, an optional cycle, stable/prerelease ordering and exhausted search bounds.

The plan lists requested changes, additional dependencies, exact versions/digests, setup handlers, configuration defaults/diffs, grant changes, retained-data implications and blockers. Its hash binds the release fingerprint, current installation revisions/locks, action, requested target and canonical configuration digest. Recompute it after acquiring the organization lock; a changed release or tenant snapshot returns 409 and requires a new preview. A plan hash is not authorization.

Persist exact selected versions and manifest digests per tenant. Updating a dependency never silently rewrites another installed module's lock. Initially, single-module updates are blocked while any installed dependent pins the old version. The Owner must explicitly uninstall those dependents with data retained, update the dependency, and reinstall/reconfigure them. Atomic multi-module upgrade orchestration is a later extension; installation of a new required dependency closure is still atomic. Explain this restriction in the preview before any writes.

## Design validation matrix

| Input or mutation of the example | Expected layer/result |
|---|---|
| Both supplied Workspace Notes versions | Schema accepts; full registry checks still required |
| Unknown root field, Python entrypoint or download URL | Schema rejects |
| manifest_version = 2 or type = third_party | Schema rejects |
| Nonempty event/AI declarations, external navigation or unbounded string config | Schema rejects |
| Wrong-typed configuration default | Schema rejects |
| Duplicate JSON object key | Parser rejects before schema |
| Duplicate permission name with different description | Semantic validator rejects |
| Capability requires an undeclared permission | Semantic validator rejects |
| Required configuration key missing from properties | Semantic validator rejects |
| Self-dependency or incompatible interval | Semantic validator/resolver rejects |
| Structurally valid manifest absent from allowlist | Registry refuses installation |

Implementation must retain positive and negative fixtures and assert failures at the correct layer. A schema-only smoke check is design evidence, not evidence that these semantic cases already pass.
