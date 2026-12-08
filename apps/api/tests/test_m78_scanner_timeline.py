from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from infra.milestone_7_8.campaign import CampaignError
from infra.milestone_7_8.pilot import scanner_timeline
from infra.milestone_7_8.pilot_cleanup import read, write_new


@pytest.mark.parametrize("case, expected", [
    ("exact", "observed"), ("other-etag", "observed"), ("empty", "observed"),
    ("query-failed", "failed-or-partial"), ("before-cutoff", "outside-observation-window"),
    ("wrong-object", "binding-error"), ("stopped", "proof-stopped"),
    ("correlation-fields", "observed"), ("wrong-field-type", "correlation-error"),
])
def test_post_cutoff_source_timeline_is_read_only(tmp_path, case, expected):
    end = datetime(2026, 12, 7, 23, 48, tzinfo=UTC)
    now = end + timedelta(seconds=-1 if case == "before-cutoff" else 55)
    rid = "/subscriptions/s/resourceGroups/target/providers/Microsoft.OperationalInsights/workspaces/w"
    object_id, workspace = str(uuid4()), str(uuid4())
    uri_hash, etag_hash = "1" * 64, "a" * 64
    upload = {"suffix": "primary", "objectVersionId": object_id, "scanDeadlineAt": end.isoformat()}
    hold = {"execution": "core-one", "upload": upload}
    ctx = SimpleNamespace(run=tmp_path, plan={"scannerTimeline": scanner_timeline.POLICY, "workspaceResourceId": rid},
                          policy=SimpleNamespace(clock=lambda: now, stop_by=end + timedelta(hours=1), require_hold=lambda: hold))
    correlation_fields = case in {"correlation-fields", "wrong-field-type"}
    if correlation_fields:
        ctx.plan["scannerTimeline"] = scanner_timeline.CORRELATION_POLICY
    root = tmp_path / "scanner-in-window"
    write_new(root / "pending-marker.json", {"executionId": "core-one", "upload": upload | {"serverScanDeadlineAt": end.isoformat()}})
    write_new(root / "worker-read.json", {"status": "observed", "objectVersionId": object_id, "executionId": "helper-one",
              "requestedAt": (end - timedelta(seconds=900)).isoformat(), "evidenceCutoffAt": end.isoformat(),
              "expectedUriSha256": uri_hash, "expectedEtagSha256": etag_hash})
    write_new(root / "worker-read-start.native.json", {"exitCode": 0, "stdout": json.dumps({"name": "helper-one"})})
    write_new(root / "worker-read-restoration.json", {"verified": True})
    if case == "stopped":
        write_new(tmp_path / "stop-proof-intent.json", {})
    ctx.get = lambda folder, label, target, version, **kw: {"id": rid, "properties": {"customerId": workspace}}
    requests = []

    def query(folder, label, args, **kw):
        assert args[:5] == ("rest", "--method", "post", "--url", f"https://api.loganalytics.io/v1/workspaces/{workspace}/query")
        body = read(Path(args[-1][1:]))
        assert body["query"] == scanner_timeline.source_query(uri_hash, etag_hash, correlation_fields=correlation_fields)
        requests.append(label)
        write_new(folder / "result.native.json", {"fixture": True})
        if case == "query-failed":
            return {"error": {"code": "PartialError"}}
        columns = ["TimeGenerated", "IngestedAt", "ScanFinishedTimeUtc", "ObjectHash", "ExactUri", "ExactETag", "EtagHash"]
        etag = etag_hash if case != "other-etag" else "b" * 64
        ingestion = end + timedelta(seconds=-10 if case == "exact" else 20)
        record = [end.isoformat(), ingestion.isoformat(), end.isoformat(),
                  uri_hash if case != "wrong-object" else "9" * 64, True, etag == etag_hash, etag]
        if correlation_fields:
            columns.extend(("ExactAccount", "Verdict", "CorrelationPresent"))
            record.extend((False, "clean", "False" if case == "wrong-field-type" else False))
        return {"tables": [{"columns": [{"name": n} for n in columns], "rows": [] if case == "empty" else [record]}]}

    ctx.call = query
    if expected == "binding-error":
        with pytest.raises(CampaignError, match="unbound object"):
            scanner_timeline.capture(ctx)
        return
    if expected == "correlation-error":
        with pytest.raises(CampaignError, match="invalid correlation fields"):
            scanner_timeline.capture(ctx)
        assert requests == ["result"]
        return
    assert scanner_timeline.capture(ctx) == expected
    receipt = read(tmp_path / "scanner-timeline/summary.json")
    assert receipt["releaseAuthority"] is False and receipt["managedAcceptance"] == "diagnostic only"
    if case in {"exact", "other-etag", "empty", "query-failed", "correlation-fields"}:
        assert requests == ["result"] and receipt["observation"] == "post-deadline"
    else:
        assert requests == []
    if case in {"exact", "other-etag"}:
        assert receipt["rows"][0]["ExactETag"] is (case == "exact")
        assert receipt["rows"][0]["providerIngestionByCutoff"] is (case == "exact")
    if correlation_fields:
        row = receipt["rows"][0]
        assert (row["ExactUri"], row["ExactETag"], row["ExactAccount"], row["Verdict"], row["CorrelationPresent"]) == (
            True, True, False, "clean", False
        )
    with pytest.raises(FileExistsError):
        scanner_timeline.capture(ctx)
    assert not (tmp_path / "proof-core/accepted.json").exists()


@pytest.mark.parametrize("sealed", [False, True])
def test_core_hold_routes_only_a_sealed_timeline(tmp_path, monkeypatch, sealed):
    from infra.milestone_7_8.pilot import core_proof_operator as operator
    from infra.milestone_7_8.pilot_validation import SCANNER_OBSERVATION

    now = datetime(2026, 12, 7, 23, 55, tzinfo=UTC)
    plan = {"scannerObservation": SCANNER_OBSERVATION}
    if sealed:
        plan["scannerTimeline"] = scanner_timeline.POLICY
    policy = SimpleNamespace(clock=lambda: now, core_by=now + timedelta(hours=1), stop_by=now + timedelta(hours=5),
                             require_hold=lambda: {"upload": {"suffix": "primary"}})
    ctx = SimpleNamespace(run=tmp_path, plan=plan, policy=policy, admit=lambda: None)
    seen = []
    monkeypatch.setattr(operator, "dispatch_proof", lambda *_args: "scanner-paused")
    monkeypatch.setattr(scanner_timeline, "capture", lambda context: seen.append(context))
    write_new(tmp_path / "scanner-in-window/worker-read-start-intent.json", {})
    assert operator.operate(ctx, "core") == "scanner-paused-independent-operations-remain-available"
    assert seen == ([ctx] if sealed else [])
