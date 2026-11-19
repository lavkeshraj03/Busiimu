# Phase 3 design artifact validation

Date: 19 November 2026. Scope: proposed schema, examples and document links only. No module runtime implementation or new lifecycle/RLS test result is claimed.

Validated locally using Python 3.12 and [jsonschema 4.26.0](https://pypi.org/project/jsonschema/4.26.0/) in an isolated temporary uv environment. Application dependencies and lockfiles were unchanged.

Passing checks:

- Draft 2020-12 meta-validation of the manifest schema.
- Structural validation of both Workspace Notes manifests.
- Meta-validation of both embedded configuration schemas and validation of their materialized defaults.
- Rejection of ten structural mutations: unknown field/download URL, unsupported manifest version, third-party type, code entrypoint, nonempty AI/event declarations, external navigation, configuration remote reference, unbounded string setting and wrong-typed default.
- Nine version-pattern cases, including rejection of leading-zero numeric versions/prereleases and unsupported build metadata.
- Local link resolution across the plan, manifest, lifecycle, API and threat documents.

The semantic failure matrix in MANIFEST.md remains implementation work: a structurally valid unknown package, undeclared permission reference, dependency cycle or incompatible version is not thereby safe or installable. Database privileges, operation atomicity, recovery and browser enforcement also remain unimplemented.

To repeat the positive schema/default checks from the repository root without changing runtime dependencies:

~~~sh
UV_CACHE_DIR=/private/tmp/busiimu-phase3-validation-cache uv run --isolated --no-project --python 3.12 --with jsonschema==4.26.0 python - <<'PY'
import json
from pathlib import Path
from jsonschema import Draft202012Validator
root = Path('docs/modules')
schema = json.loads((root / 'manifest.schema.json').read_text())
Draft202012Validator.check_schema(schema)
validator = Draft202012Validator(schema)
for path in sorted((root / 'examples').glob('*.json')):
    manifest = json.loads(path.read_text())
    validator.validate(manifest)
    config = manifest['configuration_schema']
    Draft202012Validator.check_schema(config)
    defaults = {name: field['default'] for name, field in config['properties'].items()}
    Draft202012Validator(config).validate(defaults)
print('Schema, manifest examples and configuration defaults passed.')
PY
~~~

Runtime work starts with 3A's parser/semantic validator, allowlisted registry and deterministic resolver tests. Existing application tests were not rerun for this documentation-only package; no application source, database migration, deployment configuration or live SMTP setting changed.
