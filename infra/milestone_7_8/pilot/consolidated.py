"""Admission of the shared staging fixture and its Core-dependent operations."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from uuid import UUID

from infra.milestone_7_8.campaign import CampaignError
from infra.milestone_7_8.pilot_cleanup import file_hash, read
from infra.milestone_7_8.pilot_validation import (
    APPLICATION_OPERATIONS, DELIVERY_OPERATIONS, INTERVENTION_OPERATIONS, SCANNER_MIDPOINT, SCANNER_OBSERVATION,
)

PACKAGE_ID = "private-staging-v6"
V11_ID = "private-staging-v11"
V11_BOUND = ".runtime/milestone_7_8/psv11"
V11_PREDECESSOR = "e1684f591981e3280e55e1ba2b2630ffd60b49ba0e3a23a69578c5fc99ae9c52"
V11_CLEANUP = "e4dfc1973cba1a170472d15567b26337adaf3088779625a667722c687e444bbd"
V11_MONITORING = "9f1238825b8ab5504b3daa798fa67c28bd20daafaf808e65864ed5960ec3bba6"
V11_QUALIFICATION = "9db13f585d2e4b75c57c05bcb55784319ddff09a3df8a228287be8e8562c588e"
V11_SCANNER_HOLD = SCANNER_OBSERVATION | {
    "deadlineSeconds": 900, "scannerObservationAfterSeconds": SCANNER_MIDPOINT,
    "publishWhenSecondsRemaining": 900 - SCANNER_MIDPOINT,
    "retry": False, "runDuringCore": True, "prepareAndVerifyBeforeUpload": True, "postDeadlineDispatch": False,
}
V11_OBSERVATION_SOURCES = (
    "infra/milestone_7_8/pilot/core_proof_operator.py",
    "infra/milestone_7_8/pilot/scanner_timeline.py",
    "infra/milestone_7_8/pilot_application_probe.py",
    "infra/milestone_7_8/pilot_validation.py",
)
V11_EVIDENCE = {
    "prior-native-metric-readiness.json": "native-metric-readiness/summary.json",
    "prior-account-admission.json": "account-fixture-admission-reconciled.json",
    "prior-native-grant.json": "worker-scanner-role-reconciliation.json",
    "prior-scan-source-outcomes.json": "primary-source-observations.json",
    "prior-helper-restoration.json": "helper-restoration-reconciled.json",
    "prior-scanner-timeline.json": "scanner-timeline/summary.json",
    "prior-destination-acceptance.json": "destination-readiness/accepted.json",
    "prior-integrity-windows.json": "monitoring-window-reconciliation.json",
    "prior-reader-transition.json": "portal-reader-workspace/access-transition-summary.json",
    "prior-transport-job.json": "proof-transport/artifact-terminal.json",
    "prior-transport-publication-replay.json": "transport-version-reuse-local.json",
    "prior-successor-qualification.json": "local-reconciliation/remaining-execution-scope.json",
    "prior-transport-fix.json": "local-reconciliation/transport-fix.json",
    "prior-scanner-midpoint.json": "local-reconciliation/scanner-midpoint-replay.json",
    "prior-scanner-query-analysis.json": "local-reconciliation/proposed-scanner-kusto-semantics.json",
}
V10_ID = "private-staging-v10"
V10_BOUND = ".runtime/milestone_7_8/psv10"
V10_PREDECESSOR = "052e59b5dd1bd9e5310809f1dad066ecebe0cb151e3d12bdeb594d62673a00c7"
V10_CLEANUP = "93fad148b3dfdbcccc2ac0b358c5bc35cfc0a2a6be450930611c6c8065e216c1"
V10_MONITORING = "2ecfee4588b1b1609ecadef2ac9660902bb8b2d4e7a6d12c95a7b163cac98ed3"
V10_HOST_REPLAY = "dcf780d4d72990bcc884b8c9df3bad5a321a74d99db22c20f8a5f5035152f17b"
V10_EVIDENCE = {
    "prior-host-entry-replay.json": "local-reconciliation/host-entry-worktree.json",
    "prior-scan-source-outcomes.json": "primary-source-observations.json",
    "prior-helper-restoration.json": "helper-restoration-reconciled.json",
    "prior-native-grant.json": "worker-scanner-role-reconciliation.json",
    "prior-native-metric-readiness.json": "native-metric-readiness/summary.json",
    "prior-account-admission.json": "account-fixture-admission-reconciled.json",
    "prior-integrity-windows.json": "local-reconciliation/integrity-window-reconciliation.json",
}

V9_ID = "private-staging-v9"
V9_BOUND = ".runtime/milestone_7_8/psv9"
V9_PREDECESSOR = "614867b1293a3ec9df11487c1cc518036c3f849877bd6cf49ed3a5d8a50a1682"
V9_CLEANUP = "5c11f7adbe263658cae57f4d9f4da0f0b9ffc16eefd573a55848c64057288ba1"
V9_MONITORING = "e5e006128bc91db0743dbbed229cf6de4d3b7e6bafd0a24d5b84d150a88fa1eb"
V9_GRANT_REPLAY = "fa7f86ab71a84cdc60917b7a240e76a381c8b50c18056a2b6d042971fa615bae"
V9_EVIDENCE = {
    "prior-grant-replay.json": "local-reconciliation/scoped-worker-role.json",
    "prior-native-metric-readiness.json": "native-metric-readiness/summary.json",
    "prior-account-admission.json": "account-fixture-admission-reconciled.json",
}
V8_ID = "private-staging-v8"
V8_BOUND = ".runtime/milestone_7_8/psv8"
V8_PREDECESSOR = "6eeb71d1b24457f6cedb7bbb99015c99e86ba31a6da5d8862fc2288f73fd5e13"
V8_CLEANUP = "0b3294d33b02cb4ee89e4934881a54bca689b708648748077c7a757042831ddb"
V8_MONITORING = "5408c3de2921ac2c11293c7772add27437be95cd3e2f220b4444ee643abaffe7"
V7_ID = "private-staging-v7"
V7_BOUND = ".runtime/milestone_7_8/psv7"
V7_PREDECESSOR = "7d37d0b2f1a748c0467877148bdbec06b7098c5b39512da580883bff49ceccb1"
V7_CLEANUP = "399ddbfa3cdd5ae6aff03c0eb49ce5f77fb05eb7003ff8c6b8d2daefee87fa8b"
V7_MONITORING = "142f1eeb8068d4e8105f752f7ac1a64796f5dea678e2c4ff3c015f73af04fdda"
BOUND = ".runtime/milestone_7_8/psv6"
PREDECESSOR = "e8c548adf697d66f63e4a5d70690988d2771f759239f5c53f35b8388ad4fdbbc"
V5_ID = "private-staging-v5"
V5_BOUND = ".runtime/milestone_7_8/psv5"
V5_PREDECESSOR = "c82665416a05a4d3427e88fc62c8cf04836cf96b108f41765e12a125224965e0"
V4_ID = "private-staging-v4"
V4_BOUND = ".runtime/milestone_7_8/psv4"
V4_PREDECESSOR = "f5797e580aee7c35b823bb33ea3b2c77e45988c32db88f65f7c1e95d6c9a74d0"
V3_CLEANUP = "e555cb4cba133922e410a27846b6bb3e2247031cf87850a6fd777e1e751b7493"
V4_CLEANUP = "4b8b2ff1cfa0963b0b178a48ec16d8c76a7a63d3981352673ab3a0544390f63f"
V4_MONITORING = "bd48370ed54ecc9f2a25af668dd537711b2669e100c1abf149ead30217a9c1bb"
CLEANUP = "c46c32515158f097f6ac0c6b8825212bc20d3f08447293dedf787f45386110cd"
LAST_MONITORING = "242642afeac55698e4e2abbab1b84d41e3c6d61a359dce8645ecf9d0fae6a2a9"
MONITORING = "c4a8414b2d525403c94b058bb8f685cc5f25257a176420f96f375f89f26dbb53"
MODE = "consolidated-full-core-v1"
INDEPENDENT = ("query", "telemetry", "alerts", "provider-observation")
OPERATIONS = [
    *INDEPENDENT, *APPLICATION_OPERATIONS,
    *(op for op in DELIVERY_OPERATIONS if op.startswith("activity-delivery-")), *INTERVENTION_OPERATIONS,
]
DEPENDENTS = ["delivery", "isolated-restore", "capacity", "editable-ai"]
FIXTURE = {
    "coreAccounts": ["primary", "secondary"], "distinctUsersAndWorkspaces": True,
    "initialUpload": "primary", "remainingCoreDocuments": ["queued", "deletion"],
    "capacityAdditionalAccountsAfterCore": 4,
}
OPERATOR_FILES = {
    "infra/milestone_7_8/pilot/consolidated.py",
    "infra/milestone_7_8/pilot/integrity_windows.py",
    "infra/milestone_7_8/pilot/pack_execution.py",
    "infra/milestone_7_8/pilot/helper_job_patch.py",
    "infra/milestone_7_8/pilot_application_probe.py",
    "infra/milestone_7_8/pilot_validation.py",
}
V6_OPERATOR_FILES = OPERATOR_FILES | {"infra/milestone_7_8/pilot/native_metric_readiness.py",
                                      "infra/milestone_7_8/pilot/windows_vpn_profile.py",
                                      "infra/milestone_7_8/destination_acceptance.py"}


def validate_v11_evidence(package: Path, review: dict, plans: tuple[dict, ...]) -> None:
    from infra.milestone_7_8.pilot.scanner_timeline import CORRELATION_POLICY

    for plan in plans:
        offset = plan.get("scannerObservationAfterSeconds")
        if type(offset) is not int or offset != SCANNER_MIDPOINT or plan.get("scannerTimeline") != CORRELATION_POLICY:
            raise CampaignError("the sealed primary observation time or post-cutoff projection differs")
    for name in ("operator-schedule.json", "timed/operator-schedule.json"):
        if read(package / name).get("scannerHold") != V11_SCANNER_HOLD:
            raise CampaignError("the operator schedule differs from the primary scanner window")
    receipts = read(package / "prior-disposition.json")["receipts"]
    if any(name not in review["files"] or review["files"][name] != receipts.get(original)
           for name, original in V11_EVIDENCE.items()):
        raise CampaignError("the V10 source, restoration, access or replay evidence differs")
    if file_hash(package / "prior-successor-qualification.json") != V11_QUALIFICATION:
        raise CampaignError("the retained V10 qualification differs")
    for name, digest in read(package / "prior-successor-qualification.json")["candidateSources"].items():
        if receipts.get("local-reconciliation/" + name) != digest:
            raise CampaignError("a retained scanner or transport rehearsal differs")
    verification = read(package / "local-verification.json")
    qualified = verification.get("qualifiedOperatorSources", {})
    if set(qualified) != set(V11_OBSERVATION_SOURCES) or any(
            digest != review["operatorSourceBindings"].get(name) for name, digest in qualified.items()):
        raise CampaignError("the qualified scanner and transport operators differ")


def validate_package(package: Path, review: dict) -> None:
    from infra.milestone_7_8.pilot.integrity_windows import POINTS, signal_query
    from infra.milestone_7_8.destination_acceptance import METRIC_VALUE_PROJECTION, V5_METRIC_VALUE_PROJECTION

    plan = read(package / "planned-bindings.json")
    scope = read(package / "successor-scope.json")
    manifest = read(package / "manifest.json")
    index = read(package / "index-bindings.json")
    package_id = review.get("packageId")
    expected = {
        V11_ID: (V11_ID, V11_BOUND, V11_PREDECESSOR, V11_CLEANUP),
        V10_ID: (V10_ID, V10_BOUND, V10_PREDECESSOR, V10_CLEANUP),
        V9_ID: (V9_ID, V9_BOUND, V9_PREDECESSOR, V9_CLEANUP),
        V8_ID: (V8_ID, V8_BOUND, V8_PREDECESSOR, V8_CLEANUP),
        V7_ID: (V7_ID, V7_BOUND, V7_PREDECESSOR, V7_CLEANUP),
        PACKAGE_ID: (PACKAGE_ID, BOUND, PREDECESSOR, CLEANUP),
        V5_ID: (V5_ID, V5_BOUND, V5_PREDECESSOR, V4_CLEANUP),
        V4_ID: (V4_ID, V4_BOUND, V4_PREDECESSOR, V3_CLEANUP),
    }.get(package_id)
    if (
        (review.get("packageId"), review.get("boundRuntimeDirectory"),
         review.get("supersedesReviewSha256"), scope.get("priorCleanupSha256")) != expected
        or not {"consolidated-plan.json", "carried-acceptance.json", "nov24-monitoring.json",
                "current-retail-rates.json", "local-verification.json"} <= review["files"].keys()
        or file_hash(package / "nov24-monitoring.json") != MONITORING
        or scope.get("requiresCore") != DEPENDENTS
        or scope.get("maximumDeployments") != 1 or scope.get("maximumPrimaryUploads") != 1
        or scope.get("maximumDiagnosticExecutions") != 1 or scope.get("retry") is not False
        or scope.get("integrityCapturePoints") != list(POINTS)
        or any(p.get("consolidatedScope") != MODE or p.get("accountFixture") != FIXTURE
               or p.get("sourceCommit") != review["sourceCommit"] or "coreDiagnosticScope" in p
               for p in (plan, index, scope, manifest))
        or any(p.get("scannerObservation") != SCANNER_OBSERVATION for p in (plan, scope))
        or manifest["operations"] != OPERATIONS or plan["enabledOperations"] != OPERATIONS
        or plan.get("scannerDecisionPolicy", {}).get("totalSeconds") != 900
        or index.get("enabledOperations") != ["capacity"]
        or review.get("modelAttemptsIncludingRetries") != 200 or review.get("embeddingTokens") != 160_000_000
    ):
        raise CampaignError("consolidated scope, accounts or Core dependencies differ")
    if package_id in (V5_ID, PACKAGE_ID, V7_ID, V8_ID, V9_ID, V10_ID, V11_ID):
        metric_query = package / "queries/production-signals.kql"
        current = package_id != V5_ID
        monitoring = {V11_ID: V11_MONITORING, V10_ID: V10_MONITORING, V9_ID: V9_MONITORING,
                      V8_ID: V8_MONITORING, V7_ID: V7_MONITORING,
                      PACKAGE_ID: LAST_MONITORING, V5_ID: V4_MONITORING}[package_id]
        projection = METRIC_VALUE_PROJECTION if current else V5_METRIC_VALUE_PROJECTION
        if (plan.get("verifyWorkerQueryBeforeUpload") is not True or index.get("verifyWorkerQueryBeforeUpload") is not True
                or file_hash(package / "prior-cleanup.json") != expected[3]
                or file_hash(package / "prior-monitoring.json") != monitoring
                or not metric_query.read_text(encoding="utf-8").rstrip().endswith(projection)
                or plan["queryFiles"].get("production-signals") != file_hash(metric_query)
                or manifest["compiledTemplateSha256"] != file_hash(package / "compiled/pilot.json")):
            raise CampaignError("predecessor evidence, scanner template or exact metric query differs")
        if package_id in (V7_ID, V8_ID, V9_ID, V10_ID, V11_ID):
            validate_gateway_replay(package, metric_query, plan, index)
            if package_id in (V8_ID, V9_ID, V10_ID, V11_ID):
                from infra.milestone_7_8.pilot.telemetry_release import validate_release, verify_replay_receipt

                validate_release(package, "rc-" + read(package / "release-bindings.json")["api"]["sourceTree"][:12])
                verify_replay_receipt(package)
            if package_id == V11_ID:
                validate_v11_evidence(package, review, (plan, index, scope, read(package / "consolidated-plan.json")))
            if package_id == V10_ID:
                from infra.milestone_7_8.pilot.scanner_timeline import POLICY as timeline

                if any(p.get("scannerTimeline") != timeline for p in (plan, index, scope)):
                    raise CampaignError("the one post-cutoff operator observation differs")
                receipts = read(package / "prior-disposition.json")["receipts"]
                if any(name not in review["files"] or review["files"][name] != receipts.get(original)
                       for name, original in V10_EVIDENCE.items()):
                    raise CampaignError("V9 source, eligibility or terminal evidence differs")
                replay = read(package / "prior-host-entry-replay.json")
                if (file_hash(package / "prior-host-entry-replay.json") != V10_HOST_REPLAY
                        or any(digest != review["operatorSourceBindings"].get(
                            f"infra/milestone_7_8/pilot/{name}.py")
                               for name, digest in replay["changedOperatorHashes"].items())):
                    raise CampaignError("the qualified destination or alert reader differs")
            if package_id == V9_ID:
                receipts = read(package / "prior-disposition.json")["receipts"]
                if any(review["files"].get(name) != receipts.get(original) or name not in review["files"]
                       for name, original in V9_EVIDENCE.items()):
                    raise CampaignError("the V8 metric, account or grant receipt differs")
                grant = read(package / "prior-grant-replay.json")
                if (file_hash(package / "prior-grant-replay.json") != V9_GRANT_REPLAY
                        or grant["correctedOperatorSha256"] != review["operatorSourceBindings"]["infra/milestone_7_8/pilot/scanner_operator.py"]):
                    raise CampaignError("the qualified scanner grant reader differs")
        elif current:
            rehearsal = read(package / "local-engine-proof.json")
            if (any(p.get("requireNativeMetricReadiness") is not True for p in (plan, index))
                    or rehearsal.get("querySha256") != file_hash(metric_query)
                    or rehearsal.get("originalQuerySha256") != "6a07d502ab5d47c8caa3e40ea157fd7a1b9813c63978345a1485beb35fb35bc7"
                    or rehearsal.get("evidenceClass") != "local-emulator-only"
                    or rehearsal.get("bitExactFractionalInputs") != 7 or rehearsal.get("tamperingRejected") != 2
                    or rehearsal.get("validExactIdentities") != 10 or rehearsal.get("managedRowsReclassified") != 0):
                raise CampaignError("local engine evidence or native readiness gate differs")
    query = package / "queries/integrity-source-rows.kql"
    if (query.read_text(encoding="utf-8") != signal_query(plan["release"], plan["deployment"])
            or plan["queryFiles"].get("integrity-source-rows") != file_hash(query)
            or index["queryFiles"] != plan["queryFiles"] or index["approvedQueryHashes"] != plan["approvedQueryHashes"]):
        raise CampaignError("integrity source capture must bind the deployed release and queries")
    for name, bound, operations in (
        ("approval", "planned-bindings", OPERATIONS), ("capacity-approval", "planned-bindings", ["capacity"]),
        ("index-approval", "index-bindings", ["capacity"]),
    ):
        approval = read(package / (name + ".unapproved.json"))
        if (approval.get("approved") is not False or approval["operations"] != operations
                or approval["bindingsSha256"] != file_hash(package / (bound + ".json"))
                or approval["packageSha256"] != file_hash(package / "manifest.json")):
            raise CampaignError("consolidated proof template does not bind its exact scope")

    credentials = package / "credentials/application-secrets.parameters.json"
    data = read(credentials)["parameters"]["applicationSecrets"]["value"]
    capacity = package / "timed/capacity/retained-00.json"
    auxiliary = read(capacity)["accounts"]
    provider = read(package / "credentials/provider-bindings.json")
    addresses = [data["opencanvas-pilot-email"], data["opencanvas-pilot-secondary-email"],
                 *(row["email"] for row in auxiliary)]
    if (file_hash(credentials) != plan["credentialParameterFileSha256"]
            or file_hash(capacity) != plan["capacityFixturePackageSha256"] or len(auxiliary) != 4
            or any(not isinstance(x, str) or not x.strip() for x in addresses)
            or len({address.strip().casefold() for address in addresses}) != 6
            or not all([data["opencanvas-pilot-password"], data["opencanvas-pilot-secondary-password"],
                        *(row["password"] for row in auxiliary)])
            or provider["openai"]["entitlementConfirmedByOwner"] is not True
            or provider["noProviderAuthenticationPerformed"] is not True
            or not data.get("openai-api-key") or data["openai-api-key"] == "unused-no-model-credential"):
        raise CampaignError("two Core and four conditional capacity identities must be available")


def validate_gateway_replay(package: Path, query: Path, plan: dict, index: dict) -> None:
    import hashlib

    proof = package / "local-engine-proof.json"
    data = read(proof)
    previous_release = "rc-c1d0bb1b919c"
    new_release = plan["release"]
    body = query.read_bytes()
    if (any(p.get("requireNativeMetricReadiness") is not True or p.get("requireGatewayMetricEncoding") is not True
            for p in (plan, index))
            or not re.fullmatch(r"rc-[0-9a-f]{12}", new_release) or new_release == previous_release
            or new_release.encode() not in body or previous_release.encode() in body
            or file_hash(proof) != "f83c4e9e71e64990403f357d9b268709dcf04a54cd3ec0545d4f520f40243410"
            or hashlib.sha256(body.replace(new_release.encode(), previous_release.encode())).hexdigest() != data["querySha256"]
            or data["localExactGatewaySignalIds"] != 649 or data["gatewayEncodedRows"] != 280
            or data["tamperingRejected"] != 3 or data["managedRowsReclassified"] != 0):
        raise CampaignError("V7 gateway encoding, release filter or local source replay differs")


def accepted_export(run: Path, plan: dict, operation: str) -> tuple[Path, dict]:
    from infra.milestone_7_8.pilot.core_proof_operator import proof_disposition

    root = run / ("proof-" + operation)
    path = root / "export" / (operation + ".json")
    receipt = read(path)
    marker = read(root / "accepted.json")
    execution = read(root / "evidence-execution.json")["execution"]
    terminal = read(root / "evidence-terminal.json")
    if (marker.get("operation") != operation or marker.get("resultSha256") != file_hash(path)
            or marker.get("execution") != execution or terminal["name"] != execution
            or proof_disposition(receipt, plan, execution, operation, terminal["properties"]["status"]) != "accepted"):
        raise CampaignError("the current run needs an accepted native " + operation + " export")
    return path, receipt


def require_two_signups(receipt: dict) -> tuple[str, str]:
    ids = receipt.get("userId"), receipt.get("secondaryUserId")
    try:
        valid = all(isinstance(value, str) and str(UUID(value)) == value for value in ids)
    except ValueError:
        valid = False
    if (receipt.get("accountsReady") is not True or receipt.get("accountCreated") is not True
            or receipt.get("accountActions") != {"primary": "signup", "secondary": "signup"}
            or ids[0] == ids[1] or not valid):
        raise CampaignError("two distinct same-run synthetic account signups required")
    return ids


def accepted_accounts(run: Path, plan: dict) -> tuple[str, str]:
    _, receipt = accepted_export(run, plan, "account")
    return require_two_signups(receipt)


def accepted_core(run: Path, plan: dict) -> Path:
    from infra.milestone_7_8.pilot.scanner_operator import job_binding, job_state

    primary, secondary = accepted_accounts(run, plan)
    path, receipt = accepted_export(run, plan, "core")
    fixture = receipt["fixture"]
    foreign = fixture["foreign"]
    if (fixture["userId"] != primary or foreign["userId"] != secondary
            or any(not fixture.get(k) or not foreign.get(k) or foreign[k] == fixture[k]
                   for k in ("workspaceId", "canvasId"))):
        raise CampaignError("the accepted Core fixture needs both admitted identities and independent scopes")
    root = run / "scanner-in-window"
    restore = read(root / "worker-read-restoration.json")
    last = restore.get("lastNativeReadback", "")
    if (restore.get("verified") is not True or restore.get("lastProvisioningState") != "Succeeded"
            or restore.get("differencesFromOriginal") != [] or restore.get("executionPendingOrUnknown") is not False
            or not re.fullmatch(r"worker-read-restored-[0-9]+\.native\.json", last)):
        raise CampaignError("verified helper restoration required for dependent proof")
    def native(name):
        record = read(root / name)
        if record["exitCode"] != 0:
            raise CampaignError("helper native read failed")
        body = json.loads(record["stdout"])
        if body["properties"]["provisioningState"] != "Succeeded" or body["id"].casefold() != plan["helperJobResourceId"].casefold():
            raise CampaignError("helper native readback does not match")
        return job_state(body)
    before, after = native("worker-read-original.native.json"), native(last)
    if job_binding(before) != job_binding(after) or before["properties"]["template"] != after["properties"]["template"]:
        raise CampaignError("helper native configuration or template differs")
    return path


def guard_dispatch(package: Path, arguments: list[str], inputs: dict[str, str]) -> None:
    operation = arguments[0]
    if operation not in OPERATIONS:
        raise CampaignError("operation outside consolidated approval")
    review = package / "review-package.json"
    run = package.parent / ("run-" + file_hash(review)[:8])
    if (run / "stop-proof-intent.json").exists():
        raise CampaignError("proof has stopped")
    if operation in {"account", "core"} and read(review).get("packageId") in (PACKAGE_ID, V7_ID, V8_ID, V9_ID, V10_ID, V11_ID):
        from infra.milestone_7_8.pilot.native_metric_readiness import require_accepted

        require_accepted(package, run)
    if operation == "account" or operation in INDEPENDENT:
        return
    plan = read(package / "planned-bindings.json")
    if operation == "core":
        accepted_accounts(run, plan)
        return
    fixture_path = accepted_core(run, plan)
    if "--fixture" in arguments:
        name = Path(arguments[arguments.index("--fixture") + 1]).name
        if name not in inputs or file_hash(Path(inputs[name])) != file_hash(fixture_path):
            raise CampaignError("downstream transport requires this run's accepted Core fixture")


def main() -> None:
    from infra.milestone_7_8.pilot.core_proof_operator import Campaign

    parser = argparse.ArgumentParser(description="Read the current run's dependent-stage admission.")
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--bound", type=Path, required=True)
    parser.add_argument("--stage", choices=DEPENDENTS, required=True)
    args = parser.parse_args()
    context = Campaign(args.package, args.bound)
    context.policy.check()
    context.admit()
    if context.plan.get("consolidatedScope") != MODE:
        raise CampaignError("the consolidated package is required")
    fixture = accepted_core(context.run, context.plan)
    print(json.dumps({"stage": args.stage, "coreGate": "passed", "coreExportSha256": file_hash(fixture)}))


if __name__ == "__main__":
    main()
