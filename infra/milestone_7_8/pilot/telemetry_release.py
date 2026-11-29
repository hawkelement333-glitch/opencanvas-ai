"""Bind deployment, queries and source allowlists to one signed image release."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from infra.milestone_7_8.campaign import CampaignError, parse_utc
from infra.milestone_7_8.pilot.prepare_staging_successor import write_json
from infra.milestone_7_8.pilot_cleanup import file_hash, read

PRODUCTION = ("mobius-api", "mobius-worker", "mobius-outbox")
PLANS = ("planned-bindings.json", "index-bindings.json")
V7_RESPONSE = "197ee67d71163bff95cc42c6c4d6edc7cb2c9db2965aca271c3d3c4239058862"
V7_REQUEST = "f09a59fde04e719b8ad63a52cc0e2e06ff3c2ab9e298e864f83713f8dbb0fefb"
V7_GATE = "652b83baec2563c19f18c384552a834d9bb28ab9a38bd51d27dc1c2140363db5"


def bind_release(package: Path, release: str) -> None:
    """Update the reviewed operational files in the generator's temporary directory."""
    plan = read(package / PLANS[0])
    previous = plan["release"]
    if not all(re.fullmatch(r"rc-[0-9a-f]{12}", tag) for tag in (previous, release)):
        raise CampaignError("invalid staging release tag")
    queries = {}
    approved = set()
    for name, digest in plan["queryFiles"].items():
        path = package / "queries" / (name + ".kql")
        if file_hash(path) != digest:
            raise CampaignError("previous query differs: " + name)
        path.write_bytes(path.read_bytes().replace(previous.encode(), release.encode()))
        queries[name] = file_hash(path)
        approved.add(hashlib.sha256(path.read_text(encoding="utf-8").encode()).hexdigest())
    for name in ("catalog.json", "parameters.bound.json"):
        path = package / name
        path.write_bytes(path.read_bytes().replace(previous.encode(), release.encode()))
    for name in PLANS:
        path = package / name
        data = read(path)
        data.update(release=release, queryFiles=queries, approvedQueryHashes=sorted(approved))
        data["probeTelemetrySource"]["release"] = release
        write_json(path, data)
    path = package / "destination-plan.bound.json"
    destination = read(path)
    destination["release"] = release
    for source in destination["productionSources"]:
        source["release"] = release
    write_json(path, destination)
    validate_release(package, release)


def validate_release(package: Path, release: str) -> None:
    arm = read(package / "parameters.bound.json")["parameters"]
    catalog = read(package / "catalog.json")
    destination = read(package / "destination-plan.bound.json")
    deployment = destination["deployment"]
    query = package / "queries/production-signals.kql"
    scope = f'| where Release == "{release}" and Deployment == "{deployment}"'
    query_lines = query.read_text(encoding="utf-8").splitlines()
    if (arm["release"]["value"] != release or catalog["release"] != release or catalog["deployment"] != deployment
            or arm["catalog"]["value"] != catalog or destination["release"] != release
            or [line for line in query_lines if line.startswith("| where Release ")] != [scope]):
        raise CampaignError("deployment, catalog or native metric query release differs")
    source = {"environment": "staging", "deployment": deployment, "release": release}
    records = destination["productionSources"]
    if not isinstance(records, list) or len(records) != len(PRODUCTION) or any(
        (source | {"service": service}) not in records for service in PRODUCTION
    ):
        raise CampaignError("production telemetry source identity or release differs")
    for name in PLANS:
        plan = read(package / name)
        if (plan["release"] != release or plan["deployment"] != deployment
                or plan["probeTelemetrySource"] != (source | {"service": "mobius-evidence"})
                or plan["queryFiles"].get("production-signals") != file_hash(query)):
            raise CampaignError("staging probe source, release or query hash differs")


def replay_retained_rows(package: Path) -> dict:
    from infra.milestone_7_8.destination_acceptance import rows, validate_signal_row
    from infra.milestone_7_8.pilot.native_metric_readiness import assess

    folder = package / "metric-replay"
    query = package / "queries/production-signals.kql"
    destination = read(package / "destination-plan.bound.json")
    req = read(folder / "request.json")
    response = read(folder / "native.json")
    old = read(folder / "original-gate.json")
    if (file_hash(folder / "native.json") != V7_RESPONSE or file_hash(folder / "request.json") != V7_REQUEST
            or file_hash(folder / "original-gate.json") != V7_GATE or old["status"] != "integrity-failure"
            or response["exitCode"] != 0 or req["query"] != query.read_text(encoding="utf-8")
            or old["workspace"] != destination["workspaceResourceId"]):
        raise CampaignError("retained readback, original verdict or generated query differs")
    body = json.loads(response["stdout"])
    sources = destination["productionSources"]
    begin, end = map(parse_utc, req["timespan"].split("/"))
    result = assess(body, sources, begin, end, require_gateway_encoding=True)
    if (result["status"] != "accepted" or result["returnedRows"] != 678 or result["validatedRows"] != 678
            or result["gatewayEncodedRows"] != 296 or result["rejected"] or result["atRowLimit"]):
        raise CampaignError("generated source bindings did not verify the 678 retained identities")
    original = rows({"status": 200, "result": body})[0]
    signal_id = original["SignalId"]
    altered = original | {"SignalId": ("1" if signal_id[0] == "0" else "0") + signal_id[1:]}
    try:
        validate_signal_row(altered, sources, parse_utc(original["TimeGenerated"]), set())
    except ValueError as error:
        if str(error) != "native signal content/identity differs":
            raise
    else:
        raise CampaignError("a modified SignalId passed the generated bindings")
    return {"classification": "local-replay-only", "release": destination["release"],
            "destinationPlanSha256": file_hash(package / "destination-plan.bound.json"), "querySha256": file_hash(query),
            "nativeSha256": V7_RESPONSE, "requestSha256": V7_REQUEST, "originalLiveGateSha256": V7_GATE,
            "originalLiveStatus": old["status"], "returnedRows": result["returnedRows"],
            "exactSignalIds": result["validatedRows"], "gatewayEncodedRows": result["gatewayEncodedRows"],
            "modifiedSignalIdRejected": True, "newLiveReadinessAccepted": False}


def verify_replay_receipt(package: Path) -> None:
    if read(package / "metric-replay/verification.json") != replay_retained_rows(package):
        raise CampaignError("local replay receipt differs from the generated operational package")
