from types import SimpleNamespace

import pytest

from infra.milestone_7_8.campaign import CampaignError
from infra.milestone_7_8.pilot import prepare_v7_release as package, v7_release as release


@pytest.mark.parametrize("state", ["missing", "invalid", "changed"])
def test_seal_requires_new_signatures_before_creating_final_directory(tmp_path, monkeypatch, state):
    signing = tmp_path / "signing"
    signing.mkdir()
    for target, relative in release.TARGETS.items():
        path = signing / relative
        path.parent.mkdir(exist_ok=True)
        path.write_text("{}", encoding="utf-8")
        if state != "missing" or target != "api-release-binding":
            (signing / (target + ".bundle.json")).write_text(target, encoding="utf-8")
    monkeypatch.setattr(package, "SIGNING", signing)
    monkeypatch.setattr(package, "FINAL", tmp_path / "final")
    monkeypatch.setattr(package, "check_inputs", lambda: {})
    monkeypatch.setattr(release, "verify_inputs", lambda folder: {"changed": True} if state == "changed" else {})
    monkeypatch.setattr(release, "verify_blob", lambda *args: SimpleNamespace(returncode=1, stderr=b"invalid signature"))
    with pytest.raises(CampaignError, match={"missing": "signature required", "invalid": "invalid release signature",
                                             "changed": "combined release endorsement differs"}[state]):
        package.seal()
    assert not package.FINAL.exists()


@pytest.mark.parametrize("use_v7", [False, True])
def test_retained_archive_policy_is_version_specific(tmp_path, use_v7):
    from infra.milestone_7_8.pilot import staging_exception
    from infra.milestone_7_8.pilot_cleanup import file_hash

    archive = tmp_path / "image.tar"
    archive.write_bytes(b"fixture")
    digest = release.DIGESTS["api"]
    local = {"digest": digest}
    binding = {"imageIndexDigest": digest, "archiveSha256": file_hash(archive)}
    if use_v7:
        staging_exception.validate_local_image("api", archive, local, binding, signed_v7=True)
        archive.write_bytes(b"changed")
    with pytest.raises(CampaignError, match="exact retained image and archive"):
        staging_exception.validate_local_image("api", archive, local, binding, signed_v7=use_v7)
