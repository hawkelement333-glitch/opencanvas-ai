"""Record a single retrospective operator query for a held synthetic upload."""

from __future__ import annotations

import json
import re
from datetime import timedelta
from uuid import UUID

from infra.milestone_7_8.campaign import CampaignError, parse_utc, utc
from infra.milestone_7_8.destination_acceptance import rows
from infra.milestone_7_8.pilot_cleanup import file_hash, read, write_new

POLICY = {"point": "after-primary-cutoff", "maximumQueries": 1, "maximumRows": 8,
          "maximumSecondsAfterCutoff": 300, "releaseAuthority": False}
CORRELATION_POLICY = POLICY | {"includeAccountVerdictAndCorrelationPresence": True}


def source_query(uri_hash: str, etag_hash: str, *, correlation_fields: bool = False) -> str:
    if any(not re.fullmatch(r"[0-9a-f]{64}", v) for v in (uri_hash, etag_hash)):
        raise CampaignError("scanner timeline object identity is incomplete")
    extra = ""
    if correlation_fields:
        extra = (
            ', ExactAccount=(StorageAccountName == tostring(split(tostring(split(Uri, "/")[2]), ".")[0])), '
            'Verdict=case(ScanResultType in ("No Threat Found", "No threats found"), "clean", '
            'ScanResultType == "Malicious", "infected", ScanResultType == "Error", "error", '
            'ScanResultType == "Not Scanned", "not-scanned", isempty(ScanResultType), "missing", "unrecognized"), '
            'CorrelationPresent=isnotempty(CorrelationId)'
        )
    return (
        "StorageMalwareScanningResults\n"
        "| extend Uri = iff(isnotempty(ScannedObjectUri), ScannedObjectUri, BlobUri), "
        "Etag = iff(isnotempty(ScannedObjectEtag), ScannedObjectEtag, BlobEtag)\n"
        "| extend ObjectHash = hash_sha256(tostring(split(Uri, '?')[0])), "
        "UriHash = hash_sha256(Uri), EtagHash = hash_sha256(replace_string(Etag, '\"', ''))\n"
        f'| where ObjectHash == "{uri_hash}"\n'
        "| project TimeGenerated, IngestedAt=ingestion_time(), ScanFinishedTimeUtc, "
        f'ObjectHash, ExactUri=(UriHash == "{uri_hash}"), ExactETag=(EtagHash == "{etag_hash}"), EtagHash{extra}\n'
        "| order by TimeGenerated asc | take 9"
    )


def capture(context):
    """Keep provider-reported times and matching fields separate from the worker verdict."""
    policy = context.plan.get("scannerTimeline")
    if policy not in (POLICY, CORRELATION_POLICY):
        raise CampaignError("scanner timeline requires its approved scope")
    correlation_fields = policy == CORRELATION_POLICY
    hold = context.policy.require_hold()
    folder = context.run / "scanner-timeline"
    folder.mkdir(exist_ok=False)
    source = context.run / "scanner-in-window"
    summary = {"observer": "operator", "managedAcceptance": "diagnostic only", "releaseAuthority": False}
    result_path = folder / "summary.json"

    def finish(status, **fields):
        write_new(result_path, summary | fields | {"status": status, "recordedAt": utc(context.policy.clock())})
        return status

    if (context.run / "stop-proof-intent.json").exists():
        return finish("proof-stopped")
    if not all((source / name).is_file() for name in (
        "worker-read.json", "worker-read-start.native.json", "pending-marker.json", "worker-read-restoration.json"
    )):
        return finish("worker-evidence-unavailable")
    worker = read(source / "worker-read.json")
    if worker.get("status") != "observed" or not worker.get("expectedUriSha256"):
        return finish("worker-object-identity-unavailable")
    marker = read(source / "pending-marker.json")
    submitted = read(source / "worker-read-start.native.json")
    if not read(source / "worker-read-restoration.json").get("verified"):
        return finish("helper-restoration-unverified")
    object_id = hold["upload"]["objectVersionId"]
    cutoff = parse_utc(hold["upload"]["scanDeadlineAt"])
    requested = parse_utc(worker["requestedAt"])
    if (hold["upload"]["suffix"] != "primary" or marker["executionId"] != hold["execution"]
            or marker["upload"]["objectVersionId"] != object_id or worker["objectVersionId"] != object_id
            or submitted["exitCode"] != 0 or worker["executionId"] != json.loads(submitted["stdout"])["name"]
            or parse_utc(marker["upload"]["serverScanDeadlineAt"]) != cutoff
            or parse_utc(worker["evidenceCutoffAt"]) != cutoff or cutoff - requested != timedelta(seconds=900)):
        raise CampaignError("scanner timeline differs from the original upload or cutoff")
    finish_by = min(cutoff + timedelta(seconds=POLICY["maximumSecondsAfterCutoff"]), context.policy.stop_by)
    began = context.policy.clock()
    summary.update(objectVersionId=object_id, requestedAt=utc(requested), originalCutoff=utc(cutoff),
                   workerReceiptSha256=file_hash(source / "worker-read.json"))
    if not cutoff <= began < finish_by:
        return finish("outside-observation-window")
    summary["observation"] = "post-deadline"
    from infra.milestone_7_8.pilot.core_proof_operator import NativeFailure

    rid = context.plan["workspaceResourceId"]
    try:
        workspace = context.get(folder, "workspace", rid, "2023-09-01", cutoff=finish_by)
    except NativeFailure:
        return finish("workspace-unavailable")
    if workspace["id"].casefold() != rid.casefold():
        raise CampaignError("scanner timeline workspace differs")
    customer = UUID(workspace["properties"]["customerId"])
    uri_hash, etag_hash = worker["expectedUriSha256"], worker["expectedEtagSha256"]
    request = folder / "request.json"
    wrote = context.policy.clock()
    if wrote >= finish_by or (context.run / "stop-proof-intent.json").exists():
        return finish("observation-window-closed")
    write_new(request, {"query": source_query(uri_hash, etag_hash, correlation_fields=correlation_fields),
                        "timespan": f"{utc(requested - timedelta(minutes=5))}/{utc(wrote)}"})
    summary.update(startedAt=utc(wrote), queryRequestSha256=file_hash(request))
    try:
        response = context.call(folder, "result", ("rest", "--method", "post", "--url",
            f"https://api.loganalytics.io/v1/workspaces/{customer}/query", "--resource", "https://api.loganalytics.io/",
            "--body", "@" + str(request.resolve())), allow_failure=True, cutoff=finish_by, timeout=35)
    except NativeFailure:
        response = None
    summary["nativeSha256"] = file_hash(folder / "result.native.json")
    if (context.run / "stop-proof-intent.json").exists() or context.policy.clock() >= finish_by:
        return finish("observation-window-closed")
    if not response or "error" in response:
        return finish("failed-or-partial")
    data = rows({"status": 200, "result": response})
    columns = [col["name"] for col in response["tables"][0]["columns"]]
    expected = ["TimeGenerated", "IngestedAt", "ScanFinishedTimeUtc", "ObjectHash", "ExactUri", "ExactETag", "EtagHash"]
    if correlation_fields:
        expected.extend(("ExactAccount", "Verdict", "CorrelationPresent"))
    if columns != expected:
        raise CampaignError("scanner timeline response columns differ")
    if len(data) > POLICY["maximumRows"]:
        return finish("sample-truncated", returnedRows=len(data))
    for row in data:
        if correlation_fields and (
            type(row["ExactAccount"]) is not bool or type(row["CorrelationPresent"]) is not bool
            or row["Verdict"] not in {"clean", "infected", "error", "not-scanned", "missing", "unrecognized"}
        ):
            raise CampaignError("scanner timeline returned invalid correlation fields")
        if (row["ObjectHash"] != uri_hash or type(row["ExactUri"]) is not bool or type(row["ExactETag"]) is not bool
                or not re.fullmatch(r"[a-f0-9]{64}", row["EtagHash"]) or row["ExactETag"] != (row["EtagHash"] == etag_hash)):
            raise CampaignError("scanner timeline returned an unbound object or ETag")
        parse_utc(row["TimeGenerated"])
        parse_utc(row["ScanFinishedTimeUtc"])
        row["providerIngestionByCutoff"] = (
            None if row["IngestedAt"] is None else parse_utc(row["IngestedAt"]) <= cutoff
        )
    return finish("observed", returnedRows=len(data), rows=data)
