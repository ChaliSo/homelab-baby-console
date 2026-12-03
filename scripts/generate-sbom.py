#!/usr/bin/env python3
"""Generate a deterministic SPDX 2.3 inventory from reviewed lock files."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import tomllib
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def spdx_id(value: str) -> str:
    return "SPDXRef-" + re.sub(r"[^A-Za-z0-9.-]+", "-", value).strip("-")


def package(identifier: str, name: str, version: str, download: str = "NOASSERTION") -> dict:
    return {
        "SPDXID": spdx_id(identifier),
        "name": name,
        "versionInfo": version or "NOASSERTION",
        "downloadLocation": download,
        "filesAnalyzed": False,
        "licenseConcluded": "NOASSERTION",
        "licenseDeclared": "NOASSERTION",
        "copyrightText": "NOASSERTION",
    }


def main() -> None:
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    revision = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
    ).strip()
    epoch = int(
        subprocess.check_output(
            ["git", "show", "-s", "--format=%ct", "HEAD"], cwd=ROOT, text=True
        ).strip()
    )
    created = datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    packages: list[dict] = [package("root", "homelab-baby-console", version)]
    seen: set[tuple[str, str, str]] = set()

    def add(ecosystem: str, name: str, item_version: str) -> None:
        key = (ecosystem, name, item_version)
        if key in seen:
            return
        seen.add(key)
        packages.append(package(f"{ecosystem}-{name}-{item_version}", name, item_version))

    for line in (ROOT / "babybuddy-custom/requirements.txt").read_text().splitlines():
        match = re.match(r"^([A-Za-z0-9_.-]+)==([^;\s]+)", line.strip())
        if match:
            add("pypi-babybuddy", match.group(1), match.group(2))

    npm_lock = json.loads((ROOT / "babybuddy-custom/package-lock.json").read_text())
    for path, metadata in sorted(npm_lock.get("packages", {}).items()):
        if not path or not isinstance(metadata, dict):
            continue
        name = metadata.get("name") or path.rsplit("node_modules/", 1)[-1]
        add("npm", str(name), str(metadata.get("version", "NOASSERTION")))

    uv_lock = tomllib.loads((ROOT / "wechat-ha-baby-bridge/uv.lock").read_text())
    for metadata in uv_lock.get("package", []):
        add("pypi-bridge", str(metadata["name"]), str(metadata.get("version", "NOASSERTION")))

    for line in (ROOT / "build/versions.env").read_text().splitlines():
        if not line.endswith(tuple("0123456789abcdef")) or "_BASE_IMAGE=" not in line:
            continue
        key, image = line.split("=", 1)
        add("oci", key.lower(), image)

    root_id = spdx_id("root")
    document = {
        "spdxVersion": "SPDX-2.3",
        "dataLicense": "CC0-1.0",
        "SPDXID": "SPDXRef-DOCUMENT",
        "name": f"homelab-baby-console-{version}",
        "documentNamespace": f"https://homelab.invalid/spdx/{version}/{revision}",
        "creationInfo": {"created": created, "creators": ["Tool: generate-sbom.py"]},
        "documentDescribes": [root_id],
        "packages": packages,
        "relationships": [
            {
                "spdxElementId": root_id,
                "relationshipType": "DEPENDS_ON",
                "relatedSpdxElement": item["SPDXID"],
            }
            for item in packages[1:]
        ],
    }

    output_dir = ROOT / "dist"
    output_dir.mkdir(exist_ok=True)
    output = output_dir / f"homelab-baby-console-{version}.spdx.json"
    payload = json.dumps(document, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    output.write_text(payload, encoding="utf-8")
    digest = hashlib.sha256(payload.encode()).hexdigest()
    output.with_suffix(output.suffix + ".sha256").write_text(
        f"{digest}  {output.name}\n", encoding="utf-8"
    )
    print(f"wrote {output}")


if __name__ == "__main__":
    main()
