#!/usr/bin/env python3
"""Repack the existing Ultra module with the published Soter boundary repair.

This reads two pinned release ZIPs without executing their contents. Only the
DEX, native interceptor and release metadata change; the Ultra entry is reused.
"""
from __future__ import annotations

import argparse
from copy import copy
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

ULTRA_SHA256 = "923afef899f79288cd38d9689fff745b7b8050d3d00ea2c1f92c96fe063c68c7"
FIX_SHA256 = "449f97f8d54072a874fab41fd73314c312e02c9f782b467bc866ee976578b31e"
VERSION = "6.0.19-soterfix.1_MapleSU"
CORE = "TEESimulatorRS_Core/"
REPLACEMENTS = {
    "classes.dex": (
        "ddce6835d9950d55a639a80f695a40362fb06fb4531112ef62a031db8b0d63fb",
        "55f9550db3067b1e8bd026d5b8b27c1374e056cbe8ee617fb7cfef80c36d8a5d",
    ),
    "libTEESimulator.so": (
        "5bd635b9a93f150c20274e9e00c7a51d158cda775bed16e82bd7bd23ff8261ea",
        "ae32679590a631e632098b1b72e74d9b08eedebe75fb171f21b21bea5c97ee79",
    ),
}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def build(original_path: Path, fixed_path: Path, output: Path) -> dict:
    require(sha(original_path.read_bytes()) == ULTRA_SHA256, "Ultra input hash mismatch")
    require(sha(fixed_path.read_bytes()) == FIX_SHA256, "Repair input hash mismatch")
    with ZipFile(original_path) as original, ZipFile(fixed_path) as fixed:
        require(original.testzip() is None and fixed.testzip() is None, "Input ZIP CRC mismatch")
        replacement = {}
        for name, (before, after) in REPLACEMENTS.items():
            require(sha(original.read(CORE + name)) == before, name + " preimage mismatch")
            replacement[CORE + name] = fixed.read(name)
            require(sha(replacement[CORE + name]) == after, name + " repair mismatch")
        for name in ("daemon", "inject", "supervisor", "libcertgen.so"):
            require(original.read(CORE + name) == fixed.read(name), name + " runtime mismatch")
        metadata = {
            "version": VERSION,
            "versionCode": "61901",
            "description": (
                "MapleSU_Ultra module. Fix Soter socket routing of unrelated Android "
                "Binder lifecycle calls; preserve the native module entry and existing "
                "configuration. Original: TEESimulator-RS / MapleSU; "
                "core repair: HUOKA/TEESimulator-MapleSU."
            ),
        }
        lines = original.read("payload/module.prop").decode("utf-8-sig").splitlines()
        require(all(sum(line.startswith(key + "=") for line in lines) == 1
                    for key in metadata), "Missing or duplicate release metadata")
        replacement["payload/module.prop"] = (
            "\n".join(key + "=" + metadata[key] if (key := line.partition("=")[0])
                      in metadata else line for line in lines) + "\n"
        ).encode("utf-8")
        output.parent.mkdir(parents=True, exist_ok=True)
        with ZipFile(output, "x") as candidate:
            candidate.comment = original.comment
            for info in original.infolist():
                data = replacement.get(info.filename, original.read(info.filename))
                candidate.writestr(copy(info), data)
        with ZipFile(output) as candidate:
            require(candidate.testzip() is None, "Candidate ZIP CRC mismatch")
            require(candidate.namelist() == original.namelist(), "Archive layout changed")
            changed = [name for name in original.namelist()
                       if original.read(name) != candidate.read(name)]
            require(set(changed) == set(replacement), "Unexpected changed archive member")
            receipt = {
                "version": VERSION,
                "original_sha256": ULTRA_SHA256,
                "repair_zip_sha256": FIX_SHA256,
                "package_sha256": sha(output.read_bytes()),
                "package_size": output.stat().st_size,
                "changed_members": [
                    {"path": name, "before_sha256": sha(original.read(name)),
                     "after_sha256": sha(candidate.read(name))} for name in changed
                ],
                "native_entry_sha256": sha(candidate.read("libmodule_TEESimulatorRS.so")),
                "core_source_commit": "162eb68308fa607db481337521c93e6266468340",
                "native_entry_rebuilt": False,
                "device_configuration_added": False,
            }
    return receipt


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ultra-zip", type=Path, required=True)
    parser.add_argument("--fixed-zip", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.ultra_zip, args.fixed_zip, args.out), indent=2))


if __name__ == "__main__":
    main()
