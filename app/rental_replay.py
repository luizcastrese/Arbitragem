"""python -m app.rental_replay caso.json — conferência offline do detalhe do caso."""
import argparse
import json
from pathlib import Path

from app.core.canonical import canonical_hash
from app.domain.rental_ledger import Scenario, authorization, calculate, evidence, require, same_version


def replay(case):
    manifest = case["locked_manifest"]
    unsigned = {k: v for k, v in manifest.items()
                if k not in ("platform_signature", "signature_algorithm", "manifest_hash")}
    require(canonical_hash(unsigned) == manifest["manifest_hash"], "Hash do manifesto divergente")
    pool = evidence(manifest, case["chunks"])
    memory = manifest["rental_memory"]
    same_version(memory)
    rebuilt = [calculate(Scenario.model_validate(s), pool, authorization(manifest))
               for s in memory["parameters"]["scenarios"]]
    require(canonical_hash(rebuilt) == canonical_hash(memory["scenarios"]), "Memória divergente")
    return rebuilt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", type=Path)
    args = parser.parse_args()
    try:
        scenarios = replay(json.loads(args.case.read_text(encoding="utf-8")))
    except (OSError, KeyError, ValueError, TypeError) as exc:
        parser.error(str(exc))
    print(json.dumps(scenarios, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
