"""Offline qualification and detached signature verification of the V7 release."""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from infra.milestone_7_8.campaign import CampaignError
from infra.milestone_7_8.pilot.telemetry_first import RELEASE_KEY_SHA256
from infra.milestone_7_8.pilot_cleanup import file_hash, read
from infra.milestone_7_8.pilot_validation import ROOT

BUILD_COMMIT = "a6af4d17ff2dfdd23ff77f412ce90be742586d93"
IMAGE_DIRS = {"api": "a7g", "frontend": "w7g"}
DIGESTS = {
    "api": "sha256:aa775646ecd20b8a1588870a2a204b1d782f74506319b7eb0c6f75592267a095",
    "frontend": "sha256:4fe621457f922dc2887f9fd7afbe8b2d5f42556afccb8bd2bb2d1ac418664c6e",
}
BINDINGS = {
    "api": "36714dd2b4b95743de6900c5e1b7cc25cf7a1066b35c1d1c8792a39efa5cc3ad",
    "frontend": "b1a4ade39e132d6650cf922432d13d01d5d82dbe6e8f8e9dcc03a1cf89c0fbcb",
}
ALL_SCANS = {
    "api": "d782b18ab92d73647eb0ce441a537a659ba6825ccaea9d2baf2f068d6c5f3ba5",
    "frontend": "d1880b11052766a88b0088559dace5b35030c730841b11da04bcd4a5f4efc02a",
}
HIGH_SCAN = "69933e606e8fc010c7d1df52993f413523163ac7ca1c3247fc26bdbc6c946878"
COSIGN_SHA = "cbe953787074611f1334cbf37dc1cf953995bb8c45398eb4fc7bb781d29c1f2a"
TRUST_SHA = "ef42e41833d241d7e3c945c131513a132ab8c18171e644ee8b75b963703eeea0"
CONFIG_SHA = "03d0247a65bcf6c1554c5eb242aae3cca8c0951a3a4beb8aa22b0ab48f562cc8"
SIGNER = ROOT / ".runtime/milestone_7_8/full-closure-prerequisites/signing"
PUBLIC = "opencanvas-m78-release.pub"
TOOL = SIGNER / "cosign-windows-amd64.exe"
ENDORSEMENT = "editable-release-endorsement"
TARGETS = {
    **{f"{image}-{kind}": f"{image}/{kind}.json" for image in DIGESTS
       for kind in ("release-binding", "buildkit-provenance")},
    ENDORSEMENT: ENDORSEMENT + ".json",
}


def verify_inputs(folder: Path) -> dict:
    for path, expected in ((TOOL, COSIGN_SHA), (folder / PUBLIC, RELEASE_KEY_SHA256),
                           (folder / "trust-approval.json", TRUST_SHA),
                           (folder / "offline-signing-config.json", CONFIG_SHA)):
        if file_hash(path) != expected:
            raise CampaignError("offline release trust material differs")
    artifacts = {}
    for image, index in DIGESTS.items():
        where = folder / image
        binding_path = where / "release-binding.json"
        binding = read(binding_path)
        if (file_hash(binding_path) != BINDINGS[image] or binding["imageIndexDigest"] != index
                or binding["baseCommit"] != BUILD_COMMIT or binding["scanSarifSha256"] != HIGH_SCAN):
            raise CampaignError("V7 release subject differs: " + image)
        files = {"release-binding.json": BINDINGS[image], "buildkit-provenance.json": binding["provenanceSha256"],
                 "candidate.spdx.json": binding["sbomSha256"], "runtime-package-inventory.json": binding["inventorySha256"],
                 "scout.sarif.json": HIGH_SCAN, "all.sarif.json": ALL_SCANS[image]}
        if image == "api":
            files["oci-sbom-validation.json"] = binding["ociSbomValidationSha256"]
        if any(file_hash(where / name) != expected for name, expected in files.items()):
            raise CampaignError("V7 artifact evidence differs: " + image)
        artifacts[image] = {"imageIndexDigest": index, "runtimeManifestDigest": binding["runtimeManifestDigest"],
                            "archiveSha256": binding["archiveSha256"], "files": files}
    return {"schema": "m78-local-release-endorsement-v2", "packageId": "private-staging-v7",
            "imageSourceCommit": BUILD_COMMIT, "publicKeySha256": RELEASE_KEY_SHA256,
            "trustApprovalSha256": TRUST_SHA, "artifacts": artifacts, "registryPublication": False,
            "authenticatedCiProvenance": False, "spendingAuthority": False}


def verify_blob(public: Path, bundle: Path, subject: Path) -> subprocess.CompletedProcess:
    return subprocess.run([str(TOOL), "verify-blob", "--key", str(public), "--bundle", str(bundle),
                           "--insecure-ignore-tlog", str(subject)], capture_output=True, timeout=60)


def verify_signatures(folder: Path) -> dict:
    if read(folder / (ENDORSEMENT + ".json")) != verify_inputs(folder):
        raise CampaignError("combined release endorsement differs")
    rows = []
    for name, relative in TARGETS.items():
        bundle = folder / (name + ".bundle.json")
        if not bundle.is_file():
            raise CampaignError("trusted local signature required: " + name)
        if verify_blob(folder / PUBLIC, bundle, folder / relative).returncode:
            raise CampaignError("invalid release signature: " + name)
        rows.append({"id": name, "contentSha256": file_hash(folder / relative),
                     "bundleSha256": file_hash(bundle), "verified": True})
    with tempfile.TemporaryDirectory() as directory:
        sample = Path(directory) / "changed.json"
        sample.write_bytes((folder / (ENDORSEMENT + ".json")).read_bytes() + b" ")
        result = verify_blob(folder / PUBLIC, folder / (ENDORSEMENT + ".bundle.json"), sample)
        if result.returncode != 1 or b"invalid signature" not in result.stderr.lower():
            raise CampaignError("modified release subject was not conclusively rejected")
    return {"status": "verified-local-endorsement", "publicKeySha256": RELEASE_KEY_SHA256, "targets": rows,
            "tamperedContentRejected": True, "publication": False, "authenticatedCiProvenance": False,
            "transparencyAssurance": False}
