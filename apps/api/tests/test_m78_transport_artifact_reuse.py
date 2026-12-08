from __future__ import annotations

import json
import sys
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from infra.milestone_7_8.pilot import core_proof_operator as operator
from infra.milestone_7_8.pilot.scanner_hold import ProofOperator
from infra.milestone_7_8.pilot_cleanup import file_hash, read, write_new
from infra.milestone_7_8.pilot_validation import SCANNER_OBSERVATION


@pytest.mark.parametrize("scenario", [
    "same-publication", "different-bytes", "unresolved-start", "version-mismatch", "wrong-size",
])
def test_transport_cli_uses_the_exact_prior_publication(tmp_path, monkeypatch, capsys, scenario):
    run, package, bound = [tmp_path / name for name in ("run", "package", "bound")]
    for folder in (run, package, bound):
        folder.mkdir()
    deployment = "m78p-0123456789"
    digest = "a" * 64
    prior_hash = "b" * 64 if scenario == "different-bytes" else digest
    artifact_job = "caj-" + deployment + "-artifact"
    previous = run / "proof-account"
    previous.mkdir()
    prior_version = "2025-01-02T03:04:05.1234567Z"
    prior_execution = artifact_job + "-first"
    write_new(previous / "transport.json", {
        "artifactSha256": prior_hash, "artifactName": prior_hash + ".zip", "artifactBytes": 100,
    })
    write_new(previous / "artifact-start-intent.json", {"job": artifact_job})
    if scenario != "unresolved-start":
        write_new(previous / "artifact-execution.json", {
            "artifactSha256": prior_hash, "job": artifact_job, "execution": prior_execution,
        })
        write_new(previous / "artifact-terminal.json", {
            "name": prior_execution, "properties": {"status": "Succeeded"},
        })
        prior_log = {"sha256": prior_hash, "versionId": prior_version,
                     "bytes": 99 if scenario == "wrong-size" else 100}
        write_new(previous / "artifact-console.native.json", {
            "exitCode": 0, "stdout": json.dumps(prior_log),
        })
        write_new(previous / "artifact-version-binding.json", {
            "artifactSha256": prior_hash, "nativeArtifactExecution": prior_execution,
            "versionId": "different-version" if scenario == "version-mismatch" else prior_version,
        })

    image = "sha256:" + "c" * 64
    plan = {"deployment": deployment, "imageDigest": image, "scannerObservation": SCANNER_OBSERVATION}
    write_new(package / "planned-bindings.json", plan)
    packed = {"artifactSha256": digest, "artifactName": digest + ".zip", "artifactBytes": 100,
              "artifactStagingCommand": ["stage"], "artifactStagingEnvironment": [],
              "proofCommand": ["prove"], "proofEnvironment": []}
    monkeypatch.setattr(operator, "pack", lambda *args: write_new(args[5], packed))
    monkeypatch.setattr(operator, "admit_runtime_bindings", lambda *_args, **_kw: {})
    now = datetime.now(UTC)
    policy = ProofOperator(run, {"coreReadyBy": (now + timedelta(hours=2)).isoformat(),
                                 "stopProofBy": (now + timedelta(hours=3)).isoformat()}, {})
    starts = []
    templates = {}

    def get(_path, label, _rid, _api, **_kw):
        role = label.split("-")[0]
        return {"properties": {"template": templates.get(role, {
            "containers": [{"name": role, "image": "test@" + image, "env": []}],
        })}}

    def call(path, label, _args, **_kw):
        role = label.split("-")[0]
        if label.endswith("-execution-list"):
            return []
        if label.endswith("-patch"):
            templates[role] = read(path / (role + "-patch.json"))["properties"]["template"]
            return {}
        if label.endswith("-start"):
            starts.append(role)
            return {"name": f"caj-{deployment}-{role}-fresh"}
        if "-poll-" in label:
            return {"properties": {"status": "Succeeded"}}
        assert label == "artifact-console"
        return json.dumps({"sha256": digest, "bytes": 100, "versionId": "new-version"})

    def export(_context, path, execution, operation, _cutoff):
        result = path / "fixture-export.json"
        write_new(result, {"executionId": execution, "operation": operation,
                           "result": {"classification": "transport-fixture-only",
                                      "unauthenticatedStatus": 401, "forbiddenContentStatus": 422,
                                      "destination": {"status": 200}, "expectedRows": [1, 2, 3, 4]}})
        return result

    context = SimpleNamespace(run=run, package=package, bound=bound, plan=plan, policy=policy,
                              scope="/subscriptions/fixture/resourceGroups/test", rg="test",
                              native_readbacks=lambda *_args: {"fresh": True}, admit=lambda: None,
                              remaining=lambda _cutoff: 600, get=get, call=call,
                              cleanup=lambda reason: reason)
    monkeypatch.setattr(operator, "Campaign", lambda *_args: context)
    monkeypatch.setattr(operator, "read_export", export)
    monkeypatch.setattr(sys, "argv", ["proof", "transport", "--package", str(package),
                                      "--bound", str(bound), "--execute"])
    operator.main()
    path = run / "proof-transport"
    assert read(path / "native-resource-readbacks.json") == {"fresh": True}
    outcome = capsys.readouterr().out.strip()
    if scenario in {"unresolved-start", "version-mismatch", "wrong-size"}:
        assert outcome == "unreconciled-operation"
        assert not starts
        assert not (path / "artifact-version-binding.json").exists()
        return

    assert outcome == "transport-fixture-accepted"
    version = read(path / "artifact-version-binding.json")
    if scenario == "same-publication":
        assert starts == ["evidence"]
        assert version["reusedFrom"] == "proof-account"
        assert version["priorVersionBindingSha256"] == file_hash(previous / "artifact-version-binding.json")
        assert version["versionId"] == prior_version
    else:
        assert starts == ["artifact", "evidence"]
        assert version["versionId"] == "new-version"
    assert {"name": "M78_PILOT_ARTIFACT_VERSION_ID", "value": version["versionId"]} in (
        templates["evidence"]["containers"][0]["env"]
    )
