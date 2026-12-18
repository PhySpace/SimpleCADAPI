"""Write a local Autodesk Fusion script for a trusted part program or product package."""
import argparse
import json
from pathlib import Path

from .translator import FusionTranslator, fusion_script


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="SimpleCADAPI .py part or .scadpkg")
    parser.add_argument("output", type=Path, help="Fusion script folder")
    args = parser.parse_args()
    backend = FusionTranslator()
    source, output = args.source.resolve(), args.output.resolve()
    name = output.name
    script = output / f"{name}.py"
    if script == source:
        parser.error("The output script would overwrite the source program")
    if source.suffix.lower() == ".py":
        artifact = backend.translate_notebook(source)
    elif source.suffix.lower() == ".scadpkg":
        artifact = backend.translate_product_package(source.read_bytes())
    else:
        parser.error("Expected a .py part program or .scadpkg")
    code = fusion_script(artifact.content)
    output.mkdir(parents=True, exist_ok=True)
    (output / "fusion-manifest.json").write_text(artifact.content, encoding="utf-8")
    script.write_text(code, encoding="utf-8")
    info = {"autodeskProduct":"Fusion360", "type":"script", "author":"SimpleCADAPI",
            "description":{"":"Rebuild " + name}, "version":"1.0.0", "supportedOS":"windows|mac"}
    (output / f"{name}.manifest").write_text(json.dumps(info, indent=2), encoding="utf-8")
    print(script)


if __name__ == "__main__":
    main()
