"""Prepare or independently check the private V8 review. No Azure execution."""
from __future__ import annotations

import argparse
import shutil
import tempfile
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from infra.milestone_7_8.campaign import CampaignError
from infra.milestone_7_8.pilot import consolidated as scope, staging_exception, v7_release
from infra.milestone_7_8.pilot.prepare_consolidated_staging import RUNBOOK, costing, reviewed_copy
from infra.milestone_7_8.pilot.prepare_core_staging import CONTROLLER
from infra.milestone_7_8.pilot.prepare_staging_successor import PARENT, RUNTIME, replace_once, write_json
from infra.milestone_7_8.pilot.prepare_v7_release import hashes, source_and_images, validate_unsigned_approval_boundary
from infra.milestone_7_8.pilot.telemetry_release import bind_release, replay_retained_rows
from infra.milestone_7_8.pilot_cleanup import file_hash, read, write_new
from infra.milestone_7_8.pilot_validation import ROOT

PREVIOUS = PARENT / scope.V7_ID
PRIOR = PARENT / ("run-" + scope.V8_PREDECESSOR[:8])
PREP = PARENT / "consolidated-v8-preparation"
FINAL = PARENT / scope.V8_ID
GENERATOR = "infra/milestone_7_8/pilot/prepare_release_successor.py"
BINDINGS = "infra/milestone_7_8/pilot/telemetry_release.py"
RECEIPTS = {
    "controller-prior-authority.json": CONTROLLER,
    "prior-cleanup.json": "verified-full-residue.json",
    "prior-monitoring.json": "local-reconciliation/monitoring.json",
    "prior-disposition.json": "local-reconciliation/disposition.json",
    "metric-replay/request.json": "native-metric-readiness/request.json",
    "metric-replay/native.json": "native-metric-readiness/result.native.json",
    "metric-replay/original-gate.json": "native-metric-readiness/summary.json",
}


def check(package: Path = FINAL) -> dict:
    source, images = source_and_images()
    review = read(package / "review-package.json")
    if (review["packageId"] != scope.V8_ID or review["sourceCommit"] != source or review["approved"] is not False
            or review["status"] != "sealed-awaiting-separate-approval" or review["spendingApprovalReady"] is not True
            or review["files"] != hashes(package, ("review-package.json",))
            or read(package / "release-bindings.json") != images
            or (ROOT / scope.V8_BOUND).exists() or (PARENT / ("run-" + file_hash(package / "review-package.json")[:8])).exists()):
        raise CampaignError("the sealed successor, current source or unused execution namespace differs")
    validate_unsigned_approval_boundary(package, review)
    return review


def prepare() -> Path:
    if FINAL.exists():
        check()
        return FINAL
    source, images = source_and_images()
    old = read(PREVIOUS / "review-package.json")
    terminal = read(PRIOR / "verified-full-residue.json")
    if (file_hash(PREVIOUS / "review-package.json") != scope.V8_PREDECESSOR
            or file_hash(PRIOR / "verified-full-residue.json") != scope.V8_CLEANUP
            or file_hash(PRIOR / "local-reconciliation/monitoring.json") != scope.V8_MONITORING
            or terminal["status"] != "zero-residue" or not terminal["controllerPreserved"] or not terminal["namedVaultPurged"]
            or len(terminal["counters"]) != 48 or any(type(v) is not int or v for v in terminal["counters"].values())):
        raise CampaignError("V7 review or terminal receipt differs")
    tests = read(PREP / "local-verification.json")
    if (tests["sourceCommit"] != source or tests["failed"] != 0 or tests["passed"] < 1
            or file_hash(PREP / tests["log"]) != tests["logSha256"]):
        raise CampaignError("current source qualification required")
    tag = "rc-" + images["api"]["sourceTree"][:12]
    with tempfile.TemporaryDirectory(prefix="v8-", dir=RUNTIME) as temp:
        out = Path(temp) / "review"
        out.mkdir()
        for name in old["files"]:
            reviewed_copy(PREVIOUS, old, name, out)
        for name, prior in RECEIPTS.items():
            path = out / name
            path.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(PRIOR / prior, path)
        def update(name, **fields):
            write_json(out / name, read(out / name) | fields)

        bind_release(out, tag)
        if read(out / "signing/retained-signature-verification-receipt.json") != v7_release.verify_signatures(out / "signing"):
            raise CampaignError("retained signed image subjects differ")
        previous_receipts = read(PRIOR / "local-reconciliation/disposition.json")["receipts"]
        if any(not (PRIOR / n).resolve().is_relative_to(PRIOR.resolve()) or file_hash(PRIOR / n) != h
               for n, h in previous_receipts.items()):
            raise CampaignError("V7 disposition receipt chain differs")
        carried = read(out / "carried-acceptance.json")
        accepted = [*carried["accepted"],
                    "V7 published both exact signed image digests and restored registry networking.",
                    "V7 matched 13 workbook configurations and two corrected alert rules by native readback.",
                    "V7 captured 18 native firings across 12 rules, zero recovery transitions, and seven integrity windows with no underlying signal rows."]
        carried.update(accepted=accepted, latestMonitoringSha256=scope.V8_MONITORING,
                       priorCleanupSha256=scope.V8_CLEANUP, predecessorReceipts=previous_receipts)
        write_json(out / "carried-acceptance.json", carried)
        remaining = read(out / "consolidated-plan.json")
        remaining.update(sourceCommit=source, carryForward=carried, predecessorReceipts=previous_receipts,
                         predecessorReviewSha256=scope.V8_PREDECESSOR, predecessorMonitorSha256=scope.V8_MONITORING,
                         predecessorDispositionSha256=file_hash(out / "prior-disposition.json"), verifiedCleanupSha256=scope.V8_CLEANUP,
                         pricing=read(PREP / "pricing.json"), preparedAtUtc=datetime.now(UTC).isoformat())
        write_json(out / "consolidated-plan.json", remaining)
        budget = costing(out, PREP / "retail-current.json", remaining, previous=PREVIOUS, prior_ceiling=Decimal("799.46"),
                         prior_cleanup=scope.V8_CLEANUP, prior_review=scope.V8_PREDECESSOR)
        write_json(out / "local-verification.json", tests)
        primary = read(out / "planned-bindings.json")
        docs = {name: file_hash(ROOT / name) for name in primary["reviewDocumentBindings"]}
        for name in ("planned-bindings.json", "index-bindings.json"):
            update(name, **budget, sourceCommit=source, previousAttemptReserveUsd=budget["priorAttemptReserveUsd"],
                   reviewDocumentBindings=docs, credentialParameterFile=primary["credentialParameterFile"].replace(scope.V7_ID, scope.V8_ID))
        update("destination-plan.bound.json", sourceCommit=source)
        update("manifest.json", sourceCommit=source, catalogSha256=file_hash(out / "catalog.json"),
               sourceBindings={n: file_hash(ROOT / n) for n in read(out / "manifest.json")["sourceBindings"]})
        for name, plan in (("approval", "planned-bindings"), ("index-approval", "index-bindings"), ("capacity-approval", "planned-bindings")):
            update(name + ".unapproved.json", approved=False, bindingsSha256=file_hash(out / (plan + ".json")),
                   packageSha256=file_hash(out / "manifest.json"))
        for name in ("operator-schedule.json", "timed/operator-schedule.json"):
            schedule = read(out / name)
            schedule["hardGates"]["remainingCost"] = "USD 799.46 previously reserved, 56.51 execution, 855.97 cumulative."
            write_json(out / name, schedule | {"sourceCommit": source, "supersedesScheduleSha256": file_hash(PREVIOUS / name)})
        update("successor-scope.json", sourceCommit=source, priorCleanupSha256=scope.V8_CLEANUP, operatorRuntime=scope.V8_BOUND)
        update("candidate-gate.json", sourceCommit=source)
        shutil.copyfile(ROOT / RUNBOOK, out / "EXECUTION.md")
        for path in (out / "FOUNDATION.md", *(out / "execute").glob("*.py")):
            content = path.read_text(encoding="utf-8").replace(scope.V7_ID, scope.V8_ID).replace(scope.V7_BOUND, scope.V8_BOUND)
            if path.name == "publish_staging.py":
                content = replace_once(content, 'apiSignature="unsigned",',
                    'apiSignature="verified-key-only-endorsement",frontendSignature="verified-key-only-endorsement",'
                    'signatureReceiptSha256=file_hash(pkg/"signing/retained-signature-verification-receipt.json"),')
            elif path.name == "activate_application.py":
                content = replace_once(content, 'assert published["apiSignature"]=="unsigned"',
                    'assert published["apiSignature"]==published["frontendSignature"]=="verified-key-only-endorsement"\n'
                    'assert published["signatureReceiptSha256"]==file_hash(pkg/"signing/retained-signature-verification-receipt.json")')
            if path.suffix == ".py":
                compile(content, path.name, "exec")
            path.write_bytes(content.encode())
        write_json(out / "staging-exception.json", staging_exception.RELEASE_BOUND_POLICY)
        write_new(out / "metric-replay/verification.json", replay_retained_rows(out))
        operators = set(old["operatorSourceBindings"]) | {GENERATOR, BINDINGS, "infra/milestone_7_8/pilot/prepare_v7_release.py"}
        review = old | budget | {
            "sourceCommit": source, "packageId": scope.V8_ID, "boundRuntimeDirectory": scope.V8_BOUND,
            "approved": False, "status": "sealed-awaiting-separate-approval", "spendingApprovalReady": True,
            "supersedesReviewSha256": scope.V8_PREDECESSOR, "stagingException": staging_exception.RELEASE_BOUND_POLICY,
            "operatorSourceBindings": {name: file_hash(ROOT / name) for name in operators},
            "candidateGateSha256": file_hash(out / "candidate-gate.json"),
            "priorCostReconciliationSha256": file_hash(out / "prior-cost-reconciliation.json"),
            "costReconciliationSha256": file_hash(out / "cost-reconciliation.json"), "files": hashes(out)}
        write_new(out / "review-package.json", review)
        check(out)
        out.rename(FINAL)
    return FINAL


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "check"))
    args = parser.parse_args()
    if args.action == "prepare":
        prepare()
    else:
        check()
    print(scope.V8_ID, file_hash(FINAL / "review-package.json"))
