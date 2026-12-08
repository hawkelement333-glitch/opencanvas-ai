"""Prepare or independently check a source-bound private staging successor. No Azure execution."""
from __future__ import annotations

import argparse
import shutil
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from infra.milestone_7_8.campaign import CampaignError
from infra.milestone_7_8.pilot import consolidated as scope, staging_exception, v7_release
from infra.milestone_7_8.pilot.prepare_consolidated_staging import RUNBOOK, costing, reviewed_copy
from infra.milestone_7_8.pilot.prepare_core_staging import CONTROLLER
from infra.milestone_7_8.pilot.prepare_staging_successor import PARENT, RUNTIME, replace_once, write_json
from infra.milestone_7_8.pilot.prepare_v7_release import hashes, source_and_images, validate_unsigned_approval_boundary
from infra.milestone_7_8.pilot.scanner_timeline import CORRELATION_POLICY, POLICY as TIMELINE
from infra.milestone_7_8.pilot.telemetry_release import bind_release, replay_retained_rows
from infra.milestone_7_8.pilot_cleanup import file_hash, read, write_new
from infra.milestone_7_8.pilot_validation import ROOT, SCANNER_MIDPOINT


@dataclass(frozen=True)
class Successor:
    package_id: str
    bound: str
    previous_id: str
    previous_bound: str
    predecessor: str
    cleanup: str
    monitoring: str
    prior_ceiling: Decimal
    exception: dict


V8 = Successor(scope.V8_ID, scope.V8_BOUND, scope.V7_ID, scope.V7_BOUND, scope.V8_PREDECESSOR,
               scope.V8_CLEANUP, scope.V8_MONITORING, Decimal("799.46"), staging_exception.RELEASE_BOUND_POLICY)
V9 = Successor(scope.V9_ID, scope.V9_BOUND, scope.V8_ID, scope.V8_BOUND, scope.V9_PREDECESSOR,
               scope.V9_CLEANUP, scope.V9_MONITORING, Decimal("855.97"), staging_exception.GROUP_SCOPED_GRANT_POLICY)

V10 = Successor(scope.V10_ID, scope.V10_BOUND, scope.V9_ID, scope.V9_BOUND, scope.V10_PREDECESSOR,
                scope.V10_CLEANUP, scope.V10_MONITORING, Decimal("912.48"), staging_exception.TYPED_DESTINATION_POLICY)
V11 = Successor(scope.V11_ID, scope.V11_BOUND, scope.V10_ID, scope.V10_BOUND, scope.V11_PREDECESSOR,
                scope.V11_CLEANUP, scope.V11_MONITORING, Decimal("968.99"), staging_exception.MIDPOINT_SCANNER_POLICY)

GENERATOR = "infra/milestone_7_8/pilot/prepare_release_successor.py"
BINDINGS = "infra/milestone_7_8/pilot/telemetry_release.py"
RECEIPTS = {
    "controller-prior-authority.json": CONTROLLER,
    "prior-cleanup.json": "verified-full-residue.json",
    "prior-monitoring.json": "local-reconciliation/monitoring.json",
    "prior-disposition.json": "local-reconciliation/disposition.json",
}
V7_METRICS = {
    "metric-replay/request.json": "native-metric-readiness/request.json",
    "metric-replay/native.json": "native-metric-readiness/result.native.json",
    "metric-replay/original-gate.json": "native-metric-readiness/summary.json",
}


def check(package: Path | None = None, *, target: Successor = V8) -> dict:
    if package is None:
        package = PARENT / target.package_id
    source, images = source_and_images()
    review = read(package / "review-package.json")
    if (review["packageId"] != target.package_id or review["sourceCommit"] != source or review["approved"] is not False
            or review["status"] != "sealed-awaiting-separate-approval" or review["spendingApprovalReady"] is not True
            or review["files"] != hashes(package, ("review-package.json",))
            or read(package / "release-bindings.json") != images
            or (ROOT / target.bound).exists() or (PARENT / ("run-" + file_hash(package / "review-package.json")[:8])).exists()):
        raise CampaignError("the sealed successor, current source or unused execution namespace differs")
    validate_unsigned_approval_boundary(package, review)
    return review


def prepare(target: Successor = V8) -> Path:
    previous = PARENT / target.previous_id
    prior = PARENT / ("run-" + target.predecessor[:8])
    version = target.package_id.rsplit("-", 1)[-1]
    prep = PARENT / f"consolidated-{version}-preparation"
    final = PARENT / target.package_id
    if final.exists():
        check(final, target=target)
        return final
    source, images = source_and_images()
    old = read(previous / "review-package.json")
    terminal = read(prior / "verified-full-residue.json")
    if (file_hash(previous / "review-package.json") != target.predecessor
            or file_hash(prior / "verified-full-residue.json") != target.cleanup
            or file_hash(prior / "local-reconciliation/monitoring.json") != target.monitoring
            or terminal["status"] != "zero-residue" or not terminal["controllerPreserved"] or not terminal["namedVaultPurged"]
            or len(terminal["counters"]) != 48 or any(type(v) is not int or v for v in terminal["counters"].values())):
        raise CampaignError("the predecessor review or terminal receipt differs")
    tests = read(prep / "local-verification.json")
    if (tests["sourceCommit"] != source or tests["failed"] != 0 or tests["passed"] < 1
            or file_hash(prep / tests["log"]) != tests["logSha256"]):
        raise CampaignError("current source qualification required")
    tag = "rc-" + images["api"]["sourceTree"][:12]
    with tempfile.TemporaryDirectory(prefix=version + "-", dir=RUNTIME) as temp:
        out = Path(temp) / "review"
        out.mkdir()
        for name in old["files"]:
            reviewed_copy(previous, old, name, out)
        evidence = RECEIPTS | {V8.package_id: V7_METRICS, V9.package_id: scope.V9_EVIDENCE,
                               V10.package_id: scope.V10_EVIDENCE, V11.package_id: scope.V11_EVIDENCE}[target.package_id]
        if target == V10:
            evidence["prior-disposition.json"] = "local-reconciliation/successor-inputs.json"
        for name, receipt in evidence.items():
            path = out / name
            path.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(prior / receipt, path)
        def update(name, **fields):
            write_json(out / name, read(out / name) | fields)

        bind_release(out, tag)
        if read(out / "signing/retained-signature-verification-receipt.json") != v7_release.verify_signatures(out / "signing"):
            raise CampaignError("retained signed image subjects differ")
        previous_receipts = read(out / "prior-disposition.json")["receipts"]
        if any(not (prior / n).resolve().is_relative_to(prior.resolve()) or file_hash(prior / n) != h
               for n, h in previous_receipts.items()):
            raise CampaignError("predecessor disposition receipt chain differs")
        carried = read(out / "carried-acceptance.json")
        if target == V8:
            additions = [
                "V7 published both exact signed image digests and restored registry networking.",
                "V7 matched 13 workbook configurations and two corrected alert rules by native readback.",
                "V7 captured 18 native firings across 12 rules, zero recovery transitions, and seven integrity windows with no underlying signal rows.",
            ]
        elif target == V9:
            additions = [
                "V8 accepted 670 exact native SignalIds, including 292 gateway-encoded metrics, and two distinct account signups.",
                "V8 matched 11 workbook configurations covering 13 open panels. The temporary reader saw portal error 401 on a workbook.",
                "V8 observed six evidence-integrity firings, zero recovery transitions, and zero matching source rows at readiness.",
                "V8 verified all 48 cleanup counters at zero, the named vault purge and reusable controller preservation.",
            ]
        elif target == V10:
            additions = [
                "V9 validated 499 live SignalIds, including 228 gateway-encoded metrics, and admitted both accounts.",
                "The V9 worker grant and original helper restoration passed native readback. The one upload stayed quarantined.",
                "The worker read exact, clean Blob tags and properties. Its in-window Log Analytics request succeeded with zero rows.",
                "V9 observed 27 distinct firings and three same-instance recoveries. Fourteen available integrity windows had zero source rows.",
                "V9 verified the named vault purge, 48 zero residue counters and reusable controller preservation.",
            ]
        else:
            carried["historicalTeardowns"] = [carried["previousVerifiedTeardown"], carried["verifiedTeardown"]]
            for key, receipt_path in (("previousVerifiedTeardown", previous / "prior-cleanup.json"),
                                      ("verifiedTeardown", out / "prior-cleanup.json")):
                cleanup = read(receipt_path)
                carried[key] = {
                    "atUtc": cleanup["atUtc"], "receiptSha256": file_hash(receipt_path),
                    "controllerPreserved": cleanup["controllerPreserved"], "namedVaultPurged": cleanup["namedVaultPurged"],
                    "zeroCounters": sum(type(value) is int and value == 0 for value in cleanup["counters"].values()),
                    "verifiedNativeReceiptHashes": len(cleanup["receiptsSha256"]),
                }
            additions = [
                "V10 validated 537 native SignalIds including 234 gateway-encoded rows, both accounts, and 32 typed destination rows.",
                "The worker verified clean Blob tags for the exact upload version and ETag. Its in-window workspace read returned zero rows.",
                "Native readback verified original helper restoration. One post-cutoff operator query matched URI and ETag after ingestion.",
                "V10 observed 18 distinct alert firings and one same-instance recovery. All 14 available integrity windows had zero source rows.",
                "The reader proved access before grant removal and after restoration. All five queries while revoked still returned HTTP 200.",
                "V10 verified all 48 zero residue counters, its named vault purge, access removal and preservation of the reusable controller.",
            ]
        carried.update(accepted=[*carried["accepted"], *additions], latestMonitoringSha256=target.monitoring,
                       priorCleanupSha256=target.cleanup, predecessorReceipts=previous_receipts)
        write_json(out / "carried-acceptance.json", carried)
        remaining = read(out / "consolidated-plan.json")
        remaining.update(sourceCommit=source, carryForward=carried, predecessorReceipts=previous_receipts,
                         predecessorReviewSha256=target.predecessor, predecessorMonitorSha256=target.monitoring,
                         predecessorDispositionSha256=file_hash(out / "prior-disposition.json"), verifiedCleanupSha256=target.cleanup,
                         pricing=read(prep / "pricing.json"), preparedAtUtc=datetime.now(UTC).isoformat())
        if target == V9:
            remaining["coreGate"].insert(1, "Read the assigned scanner role through its target-group URL and verify the exact narrow definition.")
            remaining["futureEvidence"]["restrictedReader"] = (
                "Use the staging operator to render workbooks. Use the temporary reader for its own workspace query. "
                "The V8 workbook blade returned 401 before any workspace control query or revocation."
            )
        extra = {}
        if target == V10:
            remaining["futureEvidence"]["scanner"] = (
                "After an unresolved primary, capture one post-cutoff operator workspace query for the same synthetic "
                "object. Record the URI and ETag comparisons and event and ingestion times. This read cannot release the upload."
            )
            remaining["futureEvidence"]["destination"] = "Use the native typed response for the bounded API and worker sample."
            extra = {"scannerTimeline": TIMELINE}
        if target == V11:
            extra = {"scannerTimeline": CORRELATION_POLICY, "scannerObservationAfterSeconds": SCANNER_MIDPOINT}
            remaining["priorTransportFixtureEvidenceSha256"] = remaining["currentTransportEvidenceSha256"]
            remaining["currentTransportEvidenceSha256"] = previous_receipts["proof-transport/artifact-terminal.json"]
            remaining["transportRehearsalSha256"] = file_hash(out / "prior-transport-publication-replay.json")
            remaining["futureEvidence"].update(
                scanner="If the primary is still pending halfway through its original 900 seconds, dispatch at most one "
                        "worker-identity diagnostic with the existing 135-second dispatch guard. Preserve each timestamped "
                        "source independently. Following a hold and verified restoration, the single post-cutoff query also "
                        "records the account match, verdict category and correlation-ID presence. It has no release authority.",
                transport="Reuse only the exact previously published same-run immutable artifact with verified native success. "
                          "Capture the positive and rejection receipts and all four exact SignalIds.",
                independentOrder="Start eligible read-only workbook, alert and infrastructure evidence while Core runs. "
                                 "Persist each result before transport when already available. Keep the single evidence "
                                 "job exclusive and obey proof stops across all checks.",
                restrictedReader="The reader proved access before and after V10 grant restoration. A denial within the "
                                 "authorized revocation interval still needs a fresh, scoped reader query.",
                exporterOutage="Requires an admitted application operator. Hold this intervention if the sealed "
                               "allowlist has no authorized principal.",
            )
        remaining.update(extra)
        write_json(out / "consolidated-plan.json", remaining)
        budget = costing(out, prep / "retail-current.json", remaining, previous=previous, prior_ceiling=target.prior_ceiling,
                         prior_cleanup=target.cleanup, prior_review=target.predecessor)
        write_json(out / "local-verification.json", tests)
        primary = read(out / "planned-bindings.json")
        docs = {name: file_hash(ROOT / name) for name in primary["reviewDocumentBindings"]}
        for name in ("planned-bindings.json", "index-bindings.json"):
            update(name, **extra, **budget, sourceCommit=source, previousAttemptReserveUsd=budget["priorAttemptReserveUsd"],
                   reviewDocumentBindings=docs, credentialParameterFile=primary["credentialParameterFile"].replace(target.previous_id, target.package_id))
        update("destination-plan.bound.json", sourceCommit=source)
        update("manifest.json", sourceCommit=source, catalogSha256=file_hash(out / "catalog.json"),
               sourceBindings={n: file_hash(ROOT / n) for n in read(out / "manifest.json")["sourceBindings"]})
        for name, plan in (("approval", "planned-bindings"), ("index-approval", "index-bindings"), ("capacity-approval", "planned-bindings")):
            update(name + ".unapproved.json", approved=False, bindingsSha256=file_hash(out / (plan + ".json")),
                   packageSha256=file_hash(out / "manifest.json"))
        for name in ("operator-schedule.json", "timed/operator-schedule.json"):
            schedule = read(out / name)
            if target == V11:
                schedule["scannerHold"] = scope.V11_SCANNER_HOLD
                schedule["acceptanceGuards"].append(remaining["futureEvidence"]["independentOrder"])
            schedule["hardGates"]["remainingCost"] = (
                f"USD {target.prior_ceiling} previously reserved, 56.51 execution, {budget['proposedCumulativeCeilingUsd']:.2f} cumulative."
            )
            write_json(out / name, schedule | {"sourceCommit": source, "supersedesScheduleSha256": file_hash(previous / name)})
        update("successor-scope.json", **extra, sourceCommit=source, priorCleanupSha256=target.cleanup, operatorRuntime=target.bound)
        update("candidate-gate.json", sourceCommit=source)
        shutil.copyfile(ROOT / RUNBOOK, out / "EXECUTION.md")
        for path in (out / "FOUNDATION.md", *(out / "execute").glob("*.py")):
            content = path.read_text(encoding="utf-8").replace(target.previous_id, target.package_id).replace(target.previous_bound, target.bound)
            if target == V8 and path.name == "publish_staging.py":
                content = replace_once(content, 'apiSignature="unsigned",',
                    'apiSignature="verified-key-only-endorsement",frontendSignature="verified-key-only-endorsement",'
                    'signatureReceiptSha256=file_hash(pkg/"signing/retained-signature-verification-receipt.json"),')
            elif target == V8 and path.name == "activate_application.py":
                content = replace_once(content, 'assert published["apiSignature"]=="unsigned"',
                    'assert published["apiSignature"]==published["frontendSignature"]=="verified-key-only-endorsement"\n'
                    'assert published["signatureReceiptSha256"]==file_hash(pkg/"signing/retained-signature-verification-receipt.json")')
            if path.suffix == ".py":
                compile(content, path.name, "exec")
            path.write_bytes(content.encode())
        write_json(out / "staging-exception.json", target.exception)
        write_json(out / "metric-replay/verification.json", replay_retained_rows(out))
        operators = set(old["operatorSourceBindings"]) | {GENERATOR, BINDINGS, "infra/milestone_7_8/pilot/prepare_v7_release.py"}
        if target in (V10, V11):
            operators.add("infra/milestone_7_8/pilot/scanner_timeline.py")
        review = old | budget | {
            "sourceCommit": source, "packageId": target.package_id, "boundRuntimeDirectory": target.bound,
            "approved": False, "status": "sealed-awaiting-separate-approval", "spendingApprovalReady": True,
            "supersedesReviewSha256": target.predecessor, "stagingException": target.exception,
            "operatorSourceBindings": {name: file_hash(ROOT / name) for name in operators},
            "candidateGateSha256": file_hash(out / "candidate-gate.json"),
            "priorCostReconciliationSha256": file_hash(out / "prior-cost-reconciliation.json"),
            "costReconciliationSha256": file_hash(out / "cost-reconciliation.json"), "files": hashes(out)}
        write_new(out / "review-package.json", review)
        check(out, target=target)
        out.rename(final)
    return final


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "check"))
    parser.add_argument("--version", choices=("8", "9", "10", "11"), default="8")
    args = parser.parse_args()
    target = {"8": V8, "9": V9, "10": V10, "11": V11}[args.version]
    if args.action == "prepare":
        prepare(target)
    else:
        check(target=target)
    print(target.package_id, file_hash(PARENT / target.package_id / "review-package.json"))
