from pathlib import Path

import yaml
from jsonschema import Draft202012Validator, FormatChecker
from openapi_spec_validator import validate

CONTRACT = Path(__file__).resolve().parents[2] / "docs" / "openapi.yaml"


def check_contract() -> tuple[dict, int]:
    spec = yaml.safe_load(CONTRACT.read_text())
    validate(spec)
    count = 0

    def check(schema, value):
        nonlocal count
        root = {"components": spec["components"], **schema}
        Draft202012Validator(root, format_checker=FormatChecker()).validate(value)
        count += 1

    def walk(node):
        if isinstance(node, dict):
            if "schema" in node:
                if "example" in node:
                    check(node["schema"], node["example"])
                for example in node.get("examples", {}).values():
                    if "value" in example:
                        check(node["schema"], example["value"])
            if "type" in node and isinstance(node.get("examples"), list):
                for value in node["examples"]:
                    check(node, value)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(spec)
    return spec, count


if __name__ == "__main__":
    spec, count = check_contract()
    print(f"OpenAPI valid: {len(spec['paths'])} paths; {count} examples checked")
