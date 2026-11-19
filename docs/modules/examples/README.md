# Manifest design examples

These are proposed manifest fixtures, not installed modules or a trusted runtime catalogue. Their migration/setup identifiers illustrate future reviewed release registrations; no corresponding migration or handler is created by this design package.

- workspace_notes-0.1.0.json: initial plain-text notes; maximum_body_length defaults to 2000.
- workspace_notes-0.2.0.json: retains the initial setup lineage and adds an explicit upgrade step plus default_category (general/project), defaulting to general.

The future 0.1.0 → 0.2.0 adapter must preserve notes, materialize the new configuration default, record the configuration/data step once, and run only against globally deployed compatible schema. Category storage, backward-compatible reads of old rows and release migration identifiers must be finalized in the implementation PR; these example IDs do not authorize runtime DDL.

Both examples deliberately use empty dependency maps. Resolver tests will add synthetic catalogue fixtures for diamonds, conflicting constraints, missing packages and required/optional cycles. Do not create unnecessary real business modules just to exercise dependency handling.
