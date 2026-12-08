"""Narrow admission for the one private synthetic Milestone 7.8 campaign."""

from __future__ import annotations

from pathlib import Path

from infra.milestone_7_8.campaign import CampaignError
from infra.milestone_7_8.pilot import consolidated, v7_release
from infra.milestone_7_8.pilot.telemetry_first import RELEASE_KEY_SHA256
from infra.milestone_7_8.pilot_cleanup import file_hash, read
from infra.milestone_7_8.pilot_validation import CORE_DIAGNOSTIC_SCOPE, SCANNER_OBSERVATION

API = "sha256:e0e6518e8f54c6151e598c6b591923dfade3e35c7b10a18dc0fc38bc22cc3c62"
FRONTEND = "sha256:1ee742b604d406ad8cc4c3c53001853ad58a033b68f4d613251ea7fc088fdb3a"
SCAN = "5f78502e2ab2d4dc741573f055a5d8325441e5659a0002b5a61bdeb7b1c2bd9a"
CVES = sorted(
    (
        "CVE-2026-107496",
        "CVE-2026-124709",
        "CVE-2026-88823",
        "CVE-2026-95692",
        "CVE-2026-107493",
        "CVE-2026-95691",
    )
)
TEMPLATE = "2002f19a05728bd9f2db207f9fb0aa7969d26ebf3af04fe9964ebb255a305cb0"
POLICY = {
    "schema": "m78-private-synthetic-staging-exception-v1",
    "target": "rg-m78-a712b8c940-target",
    "apiDigest": API,
    "apiSignature": "unsigned",
    "frontendDigest": FRONTEND,
    "frontendSignature": "retained-key-only-endorsement",
    "correctedApiSarifSha256": SCAN,
    "critical": 0,
    "highCves": CVES,
    "data": "synthetic-only",
    "publicIngress": False,
    "emailLimit": 0,
    "proofStopsAfterHours": 11,
    "exceptionExpiresAfterHours": 13,
    "productionRelease": False,
}
PRIOR_REVIEW = "51a21bf2b9284bfe54d0106dc74b7a9664ca30e5673b89fb94ef147b8a15a703"
SUCCESSOR_POLICY = {
    **POLICY,
    "schema": "m78-private-synthetic-staging-exception-v2",
    "supersedesExpiredReview": PRIOR_REVIEW,
    "approvedExecutions": 1,
    "scannerObservation": SCANNER_OBSERVATION,
}
CORE_PREDECESSOR = "0b0335d2025b87c276a2e114b309010e16f965929aca1de8178ea71a846645c1"
CORE_BOUND = ".runtime/milestone_7_8/psv3"
CORE_OPERATIONS = ["account", "core"]
INERT_MODEL_KEY = "unused-no-model-credential"
CORE_POLICY = {
    **SUCCESSOR_POLICY,
    "schema": "m78-private-synthetic-staging-exception-v3",
    "supersedesExpiredReview": CORE_PREDECESSOR,
    "coreDiagnosticScope": CORE_DIAGNOSTIC_SCOPE,
    "modelAttemptsIncludingRetries": 0,
    "embeddingTokens": 0,
}
CONSOLIDATED_POLICY = {
    **SUCCESSOR_POLICY,
    "schema": "m78-private-synthetic-staging-exception-v4",
    "supersedesExpiredReview": consolidated.V4_PREDECESSOR,
    "consolidatedScope": consolidated.MODE,
    "modelAttemptsIncludingRetries": 200,
    "embeddingTokens": 160_000_000,
}

QUERY_REPAIR_POLICY = {
    **CONSOLIDATED_POLICY,
    "schema": "m78-private-synthetic-staging-exception-v5",
    "supersedesExpiredReview": consolidated.V5_PREDECESSOR,
    "compiledScannerTemplateSha256": "f2ffba69ccf6eab20a062cdcc96a77648e3e1c7486bcd4dbb54af25dfee196f8",
}

METRIC_READBACK_POLICY = {
    **QUERY_REPAIR_POLICY,
    "schema": "m78-private-synthetic-staging-exception-v6",
    "supersedesExpiredReview": consolidated.PREDECESSOR,
}

SIGNED_RELEASE_POLICY = {
    **METRIC_READBACK_POLICY,
    "schema": "m78-private-synthetic-staging-exception-v7",
    "supersedesExpiredReview": consolidated.V7_PREDECESSOR,
    "apiDigest": v7_release.DIGESTS["api"], "frontendDigest": v7_release.DIGESTS["frontend"],
    "apiSignature": "verified-key-only-endorsement", "frontendSignature": "verified-key-only-endorsement",
    "correctedApiSarifSha256": v7_release.HIGH_SCAN, "frontendSarifSha256": v7_release.HIGH_SCAN,
    "allSeveritySarifSha256": v7_release.ALL_SCANS, "highCves": [],
    "debianInstalledAssessmentSha256": "410358284c35e176ee1542704a881d7a6e012a1e614d5a53f0351ef083e2ab6a",
}

RELEASE_BOUND_POLICY = {
    **SIGNED_RELEASE_POLICY,
    "schema": "m78-private-synthetic-staging-exception-v8",
    "supersedesExpiredReview": consolidated.V8_PREDECESSOR,
}


GROUP_SCOPED_GRANT_POLICY = {
    **RELEASE_BOUND_POLICY,
    "schema": "m78-private-synthetic-staging-exception-v9",
    "supersedesExpiredReview": consolidated.V9_PREDECESSOR,
}


TYPED_DESTINATION_POLICY = {
    **GROUP_SCOPED_GRANT_POLICY,
    "schema": "m78-private-synthetic-staging-exception-v10",
    "supersedesExpiredReview": consolidated.V10_PREDECESSOR,
}


MIDPOINT_SCANNER_POLICY = {
    **TYPED_DESTINATION_POLICY,
    "schema": "m78-private-synthetic-staging-exception-v11",
    "supersedesExpiredReview": consolidated.V11_PREDECESSOR,
}


def validate_staging_admission(package: Path, review: dict, approval: dict) -> None:
    policy_path = package / "staging-exception.json"
    policy = review.get("stagingException")
    signed_policies = (SIGNED_RELEASE_POLICY, RELEASE_BOUND_POLICY, GROUP_SCOPED_GRANT_POLICY,
                       TYPED_DESTINATION_POLICY, MIDPOINT_SCANNER_POLICY)
    signed_release = policy in signed_policies
    required = {
        "compiled/pilot.json",
        "staging-exception.json",
        "planned-bindings.json",
        "parameters.bound.json",
        "release-bindings.json",
        "signing/api/release-binding.json",
        "signing/api/scout.sarif.json",
        "signing/api/runtime-package-inventory.json",
        "signing/frontend/release-binding.json",
        "signing/frontend/buildkit-provenance.json",
        "signing/frontend/runtime-package-inventory.json",
        "signing/opencanvas-m78-release.pub",
        "signing/frontend-release-binding.bundle.json",
        "signing/frontend-buildkit-provenance.bundle.json",
        "signing/retained-signature-verification-receipt.json",
    }
    if (
        policy not in (POLICY, SUCCESSOR_POLICY, CORE_POLICY, CONSOLIDATED_POLICY, QUERY_REPAIR_POLICY,
                       METRIC_READBACK_POLICY, *signed_policies)
        or not required <= review["files"].keys()
        or read(policy_path) != policy
        or review["files"].get(policy_path.name) != file_hash(policy_path)
        or approval.get("approveStagingExceptionSha256") != file_hash(policy_path)
        or review.get("targetResourceGroup") != POLICY["target"]
        or review.get("targetRegion") != "canadacentral"
        or review.get("redisRegion") != "eastus"
        or review.get("operatorWindowHours", {}).get("proofStop") != 11
        or review.get("operatorWindowHours", {}).get("operatorCleanupExpiry") != 13
        or review.get("emailLimit") != 0
        or review.get("signedReleaseSourceCheckpoint") != (v7_release.BUILD_COMMIT if signed_release else None)
        or file_hash(package / "compiled/pilot.json") != policy.get("compiledScannerTemplateSha256", TEMPLATE)
    ):
        raise CampaignError("staging exception scope or exact approval differs")
    plan = read(package / "planned-bindings.json")
    if policy == SUCCESSOR_POLICY and (
        not {"successor-scope.json", "local-verification.json"} <= review["files"].keys()
        or review.get("supersedesReviewSha256") != PRIOR_REVIEW
        or plan.get("scannerObservation") != SCANNER_OBSERVATION
        or read(package / "successor-scope.json").get("scannerObservation") != SCANNER_OBSERVATION
        or review.get("boundRuntimeDirectory") != ".runtime/milestone_7_8/psv2"
    ):
        raise CampaignError("staging successor observation or execution scope differs")
    if signed_release or policy in (CONSOLIDATED_POLICY, QUERY_REPAIR_POLICY, METRIC_READBACK_POLICY):
        expected_policy = {consolidated.V4_ID: CONSOLIDATED_POLICY, consolidated.V5_ID: QUERY_REPAIR_POLICY,
                           consolidated.PACKAGE_ID: METRIC_READBACK_POLICY,
                           consolidated.V7_ID: SIGNED_RELEASE_POLICY,
                           consolidated.V8_ID: RELEASE_BOUND_POLICY,
                           consolidated.V9_ID: GROUP_SCOPED_GRANT_POLICY,
                           consolidated.V10_ID: TYPED_DESTINATION_POLICY,
                           consolidated.V11_ID: MIDPOINT_SCANNER_POLICY}.get(review.get("packageId"))
        if policy != expected_policy:
            raise CampaignError("staging exception does not match this package")
        consolidated.validate_package(package, review)
    if policy == CORE_POLICY:
        scope = read(package / "successor-scope.json")
        credential_path = "credentials/application-secrets.parameters.json"
        secrets = read(package / credential_path)["parameters"]["applicationSecrets"]["value"]
        if (
            not {"successor-scope.json", "local-verification.json", credential_path,
                 "current-retail-rates.json", "carried-acceptance.json"} <= review["files"].keys()
            or review.get("supersedesReviewSha256") != CORE_PREDECESSOR
            or review.get("boundRuntimeDirectory") != CORE_BOUND
            or any(candidate.get("coreDiagnosticScope") != CORE_DIAGNOSTIC_SCOPE
                   or candidate.get("scannerObservation") != SCANNER_OBSERVATION
                   for candidate in (plan, scope))
            or plan["enabledOperations"] != CORE_OPERATIONS
            or read(package / "manifest.json")["operations"] != CORE_OPERATIONS
            or read(package / "approval.unapproved.json")["operations"] != CORE_OPERATIONS
            or any(read(package / f"{kind}-approval.unapproved.json")["operations"]
                   for kind in ("index", "capacity"))
            or any(review.get(key) != 0 for key in ("modelAttemptsIncludingRetries", "embeddingTokens"))
            or secrets.get("openai-api-key") != INERT_MODEL_KEY
        ):
            raise CampaignError("Core-only staging admission differs from the sealed scope")
    arm = read(package / "parameters.bound.json")["parameters"]
    images = read(package / "release-bindings.json")
    api, frontend = images["api"], images["frontend"]
    signing = package / "signing"
    image_plans = (plan, read(package / "index-bindings.json")) if signed_release else (plan,)
    if (
        any((p["imageDigest"], p["frontendImageDigest"]) != (policy["apiDigest"], policy["frontendDigest"])
            for p in image_plans)
        or (arm["apiImageDigest"]["value"], arm["frontendImageDigest"]["value"]) != (policy["apiDigest"], policy["frontendDigest"])
        or (api["imageIndexDigest"], frontend["imageIndexDigest"]) != (policy["apiDigest"], policy["frontendDigest"])
        or arm["smtpHost"]["value"] != "disabled.mail.invalid"
        or any(op == "smtp" or op.startswith("password-reset-") for op in plan["enabledOperations"])
        or api["scanSarifSha256"] != policy["correctedApiSarifSha256"]
        or file_hash(signing / "api/scout.sarif.json") != policy["correctedApiSarifSha256"]
        or file_hash(signing / "api/runtime-package-inventory.json") != api["inventorySha256"]
        or file_hash(signing / "frontend/runtime-package-inventory.json")
        != frontend["inventorySha256"]
        or read(signing / "api/release-binding.json") != api
        or read(signing / "frontend/release-binding.json") != frontend
    ):
        raise CampaignError("staging image or inventory differs")
    if signed_release:
        indexed = {f"signing/{name}.bundle.json" for name in v7_release.TARGETS}
        if (not indexed <= review["files"].keys()
                or review["files"].get("debian-installed-assessment.json") != policy["debianInstalledAssessmentSha256"]
                or file_hash(package / "debian-installed-assessment.json") != policy["debianInstalledAssessmentSha256"]
                or read(signing / "retained-signature-verification-receipt.json") != v7_release.verify_signatures(signing)):
            raise CampaignError("V7 detached signature evidence differs")
        return
    if (api["signatureStatus"] != "unsigned" or (signing / "api-release-binding.bundle.json").exists()
            or (signing / "api-buildkit-provenance.bundle.json").exists()):
        raise CampaignError("retained unsigned API evidence differs")
    verify_frontend_endorsement(signing)


def verify_frontend_endorsement(signing: Path) -> None:
    receipt = read(signing / "retained-signature-verification-receipt.json")
    if (
        receipt["status"] != "verified-local-endorsement"
        or receipt["publicKeySha256"] != RELEASE_KEY_SHA256
        or receipt["tamperedContentRejected"] is not True
        or file_hash(signing / "opencanvas-m78-release.pub") != RELEASE_KEY_SHA256
    ):
        raise CampaignError("retained frontend signing policy differs")
    for subject in ("release-binding", "buildkit-provenance"):
        target = f"frontend-{subject}"
        expected = {
            "id": target,
            "contentSha256": file_hash(signing / "frontend" / f"{subject}.json"),
            "bundleSha256": file_hash(signing / f"{target}.bundle.json"),
            "verified": True,
        }
        if [t for t in receipt["targets"] if t["id"] == target] != [expected]:
            raise CampaignError("retained frontend endorsement differs")


def validate_local_image(image: str, archive: Path, local: dict, binding: dict, *, signed_v7: bool = False) -> None:
    expected_digest = (v7_release.DIGESTS if signed_v7 else {"api": API, "frontend": FRONTEND})[image]
    if (
        local.get("digest") != expected_digest
        or binding.get("imageIndexDigest") != expected_digest
        or file_hash(archive) != binding["archiveSha256"]
    ):
        raise CampaignError("staging publication requires the exact retained image and archive")
