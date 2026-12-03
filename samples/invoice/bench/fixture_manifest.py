"""Stage the tracked invoice snapshot for regressions that edit individual generated files."""
import json


def fixture_manifest(repo):
    manifest = json.loads((repo / "module.json").read_bytes())
    del manifest["generator"]
    sample = repo / "samples/invoice"
    manifest["sources"].extend(str(p.relative_to(repo)) for p in sorted((sample / "generated").iterdir())
                               if p.suffix in {".js", ".phs"})
    inputs = manifest["expression_providers"]["query"]["inputs"]
    slot = inputs.index("invoice-generated/metadata.json")
    inputs[slot:slot + 1] = [
        str(p.relative_to(repo)) for p in sorted((sample / "model").glob("*.json"))]
    return manifest
