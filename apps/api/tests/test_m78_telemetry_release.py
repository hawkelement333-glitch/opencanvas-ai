import json

import pytest

from infra.milestone_7_8.campaign import CampaignError
from infra.milestone_7_8.pilot import consolidated, telemetry_release
from infra.milestone_7_8.pilot_cleanup import file_hash

OLD = "rc-c1d0bb1b919c"
CURRENT = "rc-ec32a231bb41"
DEPLOYMENT = "m78p-a712b8c940"
SERVICES = ("mobius-api", "mobius-worker", "mobius-outbox")


def write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


def inputs(folder, top_level):
    (folder / "queries").mkdir()
    query = folder / "queries/production-signals.kql"
    query.write_bytes(f'Base\r\n| where Release == "{top_level}" and Deployment == "{DEPLOYMENT}"\r\n'.encode())
    source = {"deployment": DEPLOYMENT, "environment": "staging", "release": OLD}
    catalog = {"release": top_level, "deployment": DEPLOYMENT}
    write(folder / "catalog.json", catalog)
    write(folder / "parameters.bound.json", {"parameters": {"release": {"value": top_level}, "catalog": {"value": catalog}}})
    for name in ("planned-bindings.json", "index-bindings.json"):
        write(folder / name, {"release": top_level, "deployment": DEPLOYMENT, "queryFiles": {"production-signals": file_hash(query)},
                              "probeTelemetrySource": source | {"service": "mobius-evidence"}})
    write(folder / "destination-plan.bound.json", {"release": top_level, "deployment": DEPLOYMENT,
          "productionSources": [source | {"service": service} for service in SERVICES]})
    return query


@pytest.mark.parametrize("top_level", [OLD, CURRENT])
def test_generator_updates_release_even_when_only_nested_sources_are_stale(tmp_path, top_level):
    query = inputs(tmp_path, top_level)
    before = query.read_bytes()
    if top_level == CURRENT:
        with pytest.raises(CampaignError, match="production telemetry source"):
            telemetry_release.validate_release(tmp_path, CURRENT)
    telemetry_release.bind_release(tmp_path, CURRENT)
    assert query.read_bytes() == before.replace(top_level.encode(), CURRENT.encode())
    bindings = json.loads((tmp_path / "destination-plan.bound.json").read_text())
    assert [(s["service"], s["release"]) for s in bindings["productionSources"]] == [(s, CURRENT) for s in SERVICES]
    assert json.loads((tmp_path / "parameters.bound.json").read_text())["parameters"]["release"]["value"] == CURRENT
    for name in ("planned-bindings.json", "index-bindings.json"):
        assert json.loads((tmp_path / name).read_text())["probeTelemetrySource"]["release"] == CURRENT


@pytest.mark.parametrize("field", ["api", "worker", "outbox", "query", "deployment", "probe", "duplicate"])
def test_admission_rejects_each_disagreement(tmp_path, field):
    query = inputs(tmp_path, CURRENT)
    telemetry_release.bind_release(tmp_path, CURRENT)
    dest = tmp_path / "destination-plan.bound.json"
    data = json.loads(dest.read_text())
    if field in ("api", "worker", "outbox"):
        next(s for s in data["productionSources"] if s["service"] == "mobius-" + field)["release"] = OLD
        write(dest, data)
    elif field == "duplicate":
        data["productionSources"][2] = data["productionSources"][0]
        write(dest, data)
    elif field == "query":
        query.write_bytes(query.read_bytes().replace(CURRENT.encode(), OLD.encode()))
    elif field == "deployment":
        arm = tmp_path / "parameters.bound.json"
        value = json.loads(arm.read_text())
        value["parameters"]["release"]["value"] = OLD
        write(arm, value)
    else:
        idx = tmp_path / "index-bindings.json"
        value = json.loads(idx.read_text())
        value["probeTelemetrySource"]["release"] = OLD
        write(idx, value)
    with pytest.raises(CampaignError):
        telemetry_release.validate_release(tmp_path, CURRENT)


@pytest.mark.parametrize("operation", ["account", "core"])
@pytest.mark.parametrize("package_id", [consolidated.V8_ID, consolidated.V9_ID, consolidated.V10_ID])
def test_dispatch_requires_a_new_live_readback_even_with_the_packaged_replay(tmp_path, operation, package_id):
    package = tmp_path / package_id
    replay = package / "metric-replay"
    replay.mkdir(parents=True)
    review = package / "review-package.json"
    write(review, {"packageId": package_id})
    write(replay / "verification.json", {"exactSignalIds": 678, "newLiveReadinessAccepted": False})
    with pytest.raises(FileNotFoundError) as error:
        consolidated.guard_dispatch(package, [operation], {})
    run = tmp_path / ("run-" + file_hash(review)[:8])
    assert error.value.filename == str(run / "native-metric-readiness/summary.json")
