"""Prepare or locally seal private staging V7. This entry point never runs the campaign."""
from __future__ import annotations

import argparse
import hashlib
import shutil
import tempfile
from decimal import Decimal
from pathlib import Path

from infra.milestone_7_8.campaign import CampaignError
from infra.milestone_7_8.canonical_inputs import canonical_snapshot
from infra.milestone_7_8.pilot import consolidated as scope, staging_exception, v7_release as release
from infra.milestone_7_8.pilot.prepare_consolidated_staging import RUNBOOK, costing, reviewed_copy
from infra.milestone_7_8.pilot.prepare_core_staging import CONTROLLER
from infra.milestone_7_8.pilot.prepare_staging_successor import PARENT, RUNTIME, git, replace_once, write_json
from infra.milestone_7_8.pilot_cleanup import file_hash, read, validate_review, write_new
from infra.milestone_7_8.pilot_validation import ROOT

PREVIOUS = PARENT / scope.PACKAGE_ID
PRIOR_RUN = PARENT / ("run-" + scope.V7_PREDECESSOR[:8])
PREP = PARENT / "consolidated-v7-preparation"
EVIDENCE = PREP / "nov28"
SIGNING = RUNTIME / "s7g"
DRAFT = RUNTIME / "v7-inputs"
FINAL = PARENT / scope.V7_ID
FROZEN = "unsigned-input-manifest.json"
FREEZE_RECEIPT = EVIDENCE / "package-input-freeze.json"
OPERATOR = "infra/milestone_7_8/pilot/v7_release.py"


def hashes(directory: Path, exclude: tuple[str, ...] = ()) -> dict:
    return {p.relative_to(directory).as_posix(): file_hash(p) for p in sorted(directory.rglob("*"))
            if p.is_file() and p.relative_to(directory).as_posix() not in exclude}


def source_and_images() -> tuple[str, dict]:
    source = git("rev-parse", "HEAD")
    if git("status", "--porcelain") or git("branch", "--show-current") != "milestone-7-8-production-readiness-audit-local":
        raise CampaignError("a clean committed V7 source checkout is required")
    if git("stash", "list", "--format=%H").splitlines() != read(EVIDENCE / "begin.json")["protectedStashes"]:
        raise CampaignError("protected stashes differ")
    if (canonical_snapshot(source) != canonical_snapshot(release.BUILD_COMMIT)
            or git("diff", "--name-only", release.BUILD_COMMIT, source, "--",
                   *read(RUNTIME / "w7g/build-plan.json")["canonicalInputs"]["inputs"])):
        raise CampaignError("the signed images do not cover the current build inputs")
    if read(SIGNING / (release.ENDORSEMENT + ".json")) != release.verify_inputs(SIGNING):
        raise CampaignError("frozen signing subjects differ")
    images = {}
    for name, folder in release.IMAGE_DIRS.items():
        archive = RUNTIME / folder / "image.tar"
        binding = read(SIGNING / name / "release-binding.json")
        staging_exception.validate_local_image(name, archive, {"digest": release.DIGESTS[name]}, binding, signed_v7=True)
        images[name] = binding
    return source, images


def publish_script(script: str) -> str:
    replacements = (
        ("import API, FRONTEND, validate_local_image",
         "import validate_local_image\nfrom infra.milestone_7_8.pilot.v7_release import DIGESTS, IMAGE_DIRS"),
        ('inputs={"api":(API,"opencanvas-api","a6"),"frontend":(FRONTEND,"opencanvas-web","web3")}',
         'inputs={kind:(DIGESTS[kind],repository,IMAGE_DIRS[kind]) for kind,repository in '
         '[("api","opencanvas-api"),("frontend","opencanvas-web")]}'),
        ('(base.parent/"a6" if image=="api" else base.parent/"full-closure-local"/folder)', '(base.parent/folder)'),
        ('validate_local_image(image,archive,ident,imgdata[image])',
         'validate_local_image(image,archive,ident,imgdata[image],signed_v7=True)'),
    )
    for old, new in replacements:
        script = replace_once(script, old, new)
    compile(script, "publish_staging.py", "exec")
    return script


def prepare() -> Path:
    if DRAFT.exists():
        check_inputs()
        return DRAFT
    source, images = source_and_images()
    review = read(PREVIOUS / "review-package.json")
    remaining = read(PREP / "remaining-plan.draft.json")
    if (file_hash(PREVIOUS / "review-package.json") != scope.V7_PREDECESSOR or FINAL.exists()
            or (ROOT / scope.V7_BOUND).exists() or FREEZE_RECEIPT.exists()
            or remaining["predecessorReviewSha256"] != scope.V7_PREDECESSOR):
        raise CampaignError("the previous review or unused V7 target differs")
    for name, digest in remaining["predecessorReceipts"].items():
        path = (PRIOR_RUN / name).resolve()
        if not path.is_relative_to(PRIOR_RUN.resolve()) or file_hash(path) != digest:
            raise CampaignError("predecessor receipt differs: " + name)
    teardown = read(PRIOR_RUN / "verified-full-residue.json")
    if (file_hash(PRIOR_RUN / "verified-full-residue.json") != scope.V7_CLEANUP or len(teardown["counters"]) != 48
            or any(type(v) is not int or v != 0 for v in teardown["counters"].values())
            or teardown["controllerPreserved"] is not True or teardown["namedVaultPurged"] is not True):
        raise CampaignError("previous teardown is incomplete")
    qualification = read(EVIDENCE / "local-qualification.json")
    if (qualification["sourceCommit"] != source or qualification["failed"] != 0 or qualification["passed"] < 1
            or file_hash(EVIDENCE / qualification["log"]) != qualification["logSha256"]):
        raise CampaignError("local V7 qualification differs")
    remaining["pricing"] = read(EVIDENCE / "pricing.json")
    primary = read(PREVIOUS / "planned-bindings.json")
    tag = "rc-" + images["api"]["sourceTree"][:12]
    with tempfile.TemporaryDirectory(prefix="v7prep-", dir=RUNTIME) as tmp:
        out = Path(tmp) / "inputs"
        out.mkdir()
        for name in review["files"]:
            if not name.startswith(("signing/", "retained-scan-evidence/")):
                reviewed_copy(PREVIOUS, review, name, out)
        def update(name, values):
            write_json(out / name, read(out / name) | values)
        def copy(origin, name):
            target = out / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(origin, target)
        for name, original in {
            "controller-prior-authority.json": CONTROLLER, "prior-cleanup.json": "verified-full-residue.json",
            "prior-monitoring.json": "local-reconciliation/monitoring.json",
            "private-replay.json": "local-reconciliation/gateway-content-replay.json",
            "local-engine-proof.json": "local-reconciliation/kusto-local/local-engine-proof.json",
            "emulator-terminal.json": "local-reconciliation/kusto-local/emulator-terminal.json",
        }.items():
            copy(PRIOR_RUN / original, name)
        for name in ("remaining-findings.json", "remaining-findings.md", "gateway-image-smoke.json",
                     "debian-package-dispositions.json", "debian-installed-assessment.json",
                     "previous-images-same-day-comparison.json", "signer-rehearsal.json"):
            copy(EVIDENCE / name, name)
        copy(PREP / "gateway-correction-focused.json", "gateway-correction-focused.json")
        for name in [release.PUBLIC, "trust-approval.json", "offline-signing-config.json", release.ENDORSEMENT + ".json"]:
            copy(SIGNING / name, "signing/" + name)
        for image in images:
            shutil.copytree(SIGNING / image, out / "signing" / image)
        write_json(out / "release-bindings.json", images)
        write_json(out / "local-verification.json", qualification)
        write_json(out / "carried-acceptance.json", remaining["carryForward"] | {
            "priorCleanupSha256": scope.V7_CLEANUP, "latestMonitoringSha256": scope.V7_MONITORING,
            "predecessorReceipts": remaining["predecessorReceipts"]})
        identity = {"sourceCommit": source, "consolidatedScope": scope.MODE, "accountFixture": scope.FIXTURE}
        write_json(out / "consolidated-plan.json", remaining | identity | {"status": "proposed-for-separate-approval"})
        budget = costing(out, EVIDENCE / "retail-current.json", remaining, previous=PREVIOUS,
                         prior_ceiling=Decimal("742.95"), prior_cleanup=scope.V7_CLEANUP, prior_review=scope.V7_PREDECESSOR)

        # Preserve the byte representation of every KQL expression except its release literal.
        queries = {}
        approved_queries = set()
        for name, digest in primary["queryFiles"].items():
            path = out / "queries" / (name + ".kql")
            if file_hash(path) != digest:
                raise CampaignError("previous query differs: " + name)
            path.write_bytes(path.read_bytes().replace(primary["release"].encode(), tag.encode()))
            queries[name] = file_hash(path)
            approved_queries.add(hashlib.sha256(path.read_text(encoding="utf-8").encode()).hexdigest())
        for name in ("catalog.json", "parameters.bound.json"):
            path = out / name
            path.write_bytes(path.read_bytes().replace(primary["release"].encode(), tag.encode()))
        arm = read(out / "parameters.bound.json")
        for kind, value in images.items():
            arm["parameters"][kind + "ImageDigest"]["value"] = value["imageIndexDigest"]
        if arm["parameters"]["catalog"]["value"] != read(out / "catalog.json") or arm["parameters"]["release"]["value"] != tag:
            raise CampaignError("ARM release or workbook and alert catalog differs")
        write_json(out / "parameters.bound.json", arm)
        docs = {name: file_hash(ROOT / name) for name in primary["reviewDocumentBindings"]}
        for name in ("planned-bindings.json", "index-bindings.json"):
            update(name, identity | budget | {
                "requireNativeMetricReadiness": True, "requireGatewayMetricEncoding": True, "release": tag,
                "imageDigest": release.DIGESTS["api"], "frontendImageDigest": release.DIGESTS["frontend"],
                "candidateCanonicalInputSha256": images["api"]["canonicalBuildInputSha256"],
                "frontendCanonicalInputSha256": images["frontend"]["canonicalInputSha256"],
                "candidateSourceTree": images["api"]["sourceTree"], "queryFiles": queries,
                "approvedQueryHashes": sorted(approved_queries), "reviewDocumentBindings": docs,
                "credentialParameterFile": primary["credentialParameterFile"].replace(scope.PACKAGE_ID, scope.V7_ID),
                "previousAttemptReserveUsd": budget["priorAttemptReserveUsd"]})
        update("destination-plan.bound.json", {"sourceCommit": source, "release": tag, "imageDigest": release.DIGESTS["api"]})
        manifest = read(out / "manifest.json")
        update("manifest.json", identity | {"release": tag, "catalogSha256": file_hash(out / "catalog.json"),
               "sourceBindings": {name: file_hash(ROOT / name) for name in manifest["sourceBindings"]}})
        for name, binding in (("approval", "planned-bindings"), ("index-approval", "index-bindings"),
                              ("capacity-approval", "planned-bindings")):
            update(name + ".unapproved.json", {"approved": False, "bindingsSha256": file_hash(out / (binding + ".json")),
                                               "packageSha256": file_hash(out / "manifest.json")})
        for name in ("operator-schedule.json", "timed/operator-schedule.json"):
            schedule = read(out / name)
            schedule["hardGates"]["remainingCost"] = "USD 742.95 previously reserved, 56.51 execution, 799.46 cumulative."
            write_json(out / name, schedule | identity | {"supersedesScheduleSha256": file_hash(PREVIOUS / name)})
        update("successor-scope.json", identity | {"priorCleanupSha256": scope.V7_CLEANUP,
               "operatorRuntime": scope.V7_BOUND, "cleanupFallback": remaining["cleanup"],
               "independent": remaining["independentWhileCoreHeld"]})
        for path in [out / "FOUNDATION.md", *(out / "execute").glob("*.py")]:
            script = path.read_text(encoding="utf-8").replace(scope.PACKAGE_ID, scope.V7_ID).replace(scope.BOUND, scope.V7_BOUND)
            if path.name == "publish_staging.py":
                script = publish_script(script)
            if path.suffix == ".py":
                compile(script, path.name, "exec")
            path.write_bytes(script.encode())
        copy(ROOT / RUNBOOK, "EXECUTION.md")
        write_json(out / "staging-exception.json", staging_exception.SIGNED_RELEASE_POLICY)
        write_json(out / "candidate-gate.json", {"sourceCommit": source, "imageSourceCommit": release.BUILD_COMMIT,
                   "critical": 0, "high": 0, "allSeverityReportSha256": file_hash(out / "remaining-findings.json"),
                   "signaturePolicy": "five verified offline detached signatures", "productionRelease": False})
        review.update(budget | {"sourceCommit": source, "packageId": scope.V7_ID, "boundRuntimeDirectory": scope.V7_BOUND,
                      "approved": False, "spendingApprovalReady": False, "status": "awaiting-local-signatures",
                      "signedReleaseSourceCheckpoint": release.BUILD_COMMIT, "supersedesReviewSha256": scope.V7_PREDECESSOR,
                      "stagingException": staging_exception.SIGNED_RELEASE_POLICY,
                      "operatorSourceBindings": {name: file_hash(ROOT / name) for name in set(review["operatorSourceBindings"]) | {OPERATOR}},
                      "candidateGateSha256": file_hash(out / "candidate-gate.json"),
                      "priorCostReconciliationSha256": file_hash(out / "prior-cost-reconciliation.json"),
                      "costReconciliationSha256": file_hash(out / "cost-reconciliation.json"), "files": hashes(out)})
        scope.validate_package(out, review)
        write_new(out / FROZEN, review)
        out.rename(DRAFT)
    write_new(FREEZE_RECEIPT, {"packageId": scope.V7_ID, "sourceCommit": source,
              "unsignedInputManifestSha256": file_hash(DRAFT / FROZEN), "reviewPackageSha256": None})
    return DRAFT


def check_inputs() -> dict:
    source, images = source_and_images()
    frozen = read(DRAFT / FROZEN)
    if (read(FREEZE_RECEIPT).get("unsignedInputManifestSha256") != file_hash(DRAFT / FROZEN)
            or source != frozen["sourceCommit"] or frozen["approved"] is not False or frozen["spendingApprovalReady"] is not False
            or hashes(DRAFT, (FROZEN,)) != frozen["files"] or read(DRAFT / "release-bindings.json") != images
            or release.verify_inputs(DRAFT / "signing") != read(SIGNING / (release.ENDORSEMENT + ".json"))):
        raise CampaignError("frozen V7 review inputs differ")
    scope.validate_package(DRAFT, frozen)
    return frozen


def validate_unsigned_approval_boundary(out: Path, review: dict) -> None:
    # Local validation uses an in-memory example timestamp. No approval is written.
    validate_review(out, {"approved": True, "sourceHead": review["sourceCommit"],
                          "reviewPackageSha256": file_hash(out / "review-package.json"),
                          "approveStagingExceptionSha256": file_hash(out / "staging-exception.json"),
                          "approveExactQuotaFallback": True, "approvedAt": "2030-01-01T00:00:30Z",
                          "executionStartAt": "2030-01-01T00:01:00Z"})


def seal() -> Path:
    frozen = check_inputs()
    verified = release.verify_signatures(SIGNING)
    if FINAL.exists():
        review = read(FINAL / "review-package.json")
        if (review["sourceCommit"] != frozen["sourceCommit"] or review["packageId"] != scope.V7_ID
                or read(FINAL / "signing/retained-signature-verification-receipt.json") != verified):
            raise CampaignError("an incompatible final review already exists")
        validate_unsigned_approval_boundary(FINAL, review)
        return FINAL
    with tempfile.TemporaryDirectory(prefix="v7seal-", dir=RUNTIME) as tmp:
        out = Path(tmp) / "review"
        for name in frozen["files"]:
            reviewed_copy(DRAFT, frozen, name, out)
        for name in release.TARGETS:
            filename = name + ".bundle.json"
            shutil.copyfile(SIGNING / filename, out / "signing" / filename)
        write_new(out / "signing/retained-signature-verification-receipt.json", verified)
        review = frozen | {"status": "sealed-awaiting-separate-approval", "spendingApprovalReady": True,
                           "files": hashes(out)}
        write_new(out / "review-package.json", review)
        validate_unsigned_approval_boundary(out, review)
        if (PARENT / ("run-" + file_hash(out / "review-package.json")[:8])).exists() or (ROOT / scope.V7_BOUND).exists():
            raise CampaignError("the execution journal or runtime already exists")
        out.rename(FINAL)
    return FINAL


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "check-inputs", "seal"))
    args = parser.parse_args()
    if args.action == "seal":
        path = seal() / "review-package.json"
        print("Sealed private-staging-v7", file_hash(path))
        print("Execution forecast USD 40.0821, execution ceiling USD 56.51, cumulative ceiling USD 799.46")
    elif args.action == "prepare":
        print("Local V7 input directory", prepare())
    else:
        print("Verified frozen V7 inputs", len(check_inputs()["files"]))


if __name__ == "__main__":
    main()
