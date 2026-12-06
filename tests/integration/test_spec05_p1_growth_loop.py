from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from muse.api.app import create_app
from muse.config import AppConfig
from muse.container import AppContainer, build_container
from muse.infrastructure.secrets.secret_store import InMemorySecretBackend


def _setup_channel_with_approved_skill(tmp_path: Path) -> tuple[AppContainer, TestClient, str, str]:
    cfg = AppConfig(
        MUSE_STORAGE_ROOT=tmp_path / "storage",
        MUSE_SQLITE_PATH=tmp_path / "storage" / "db" / "spec05_test.sqlite3",
        MUSE_SECRET_BACKEND="memory",
        MUSE_LLM_BACKEND="fake",
    )
    container = build_container(cfg, secret_backend_override=InMemorySecretBackend(), env_override={})
    client = TestClient(create_app(container, start_embedded_worker=False))

    ch = client.post(
        "/api/v1/channels",
        json={
            "name": "Kênh Học Nhanh Mỗi Ngày",
            "platform": "youtube",
            "profile": {"niche": "kỹ năng tự học", "language": "vi"},
        },
    ).json()
    ch_id = ch["id"]

    client.post(
        f"/api/v1/channels/{ch_id}/examples",
        json={
            "source_type": "manual_url",
            "source_ref": "https://youtube.com/shorts/learn_01",
            "observed_at": "2026-12-05T10:00:00Z",
            "rights_basis": "owned_channel_manual",
            "metadata": {
                "title": "Cách nhớ từ vựng lâu gấp đôi?",
                "transcript_or_script": "Lặp lại ngắt quãng giúp não củng cố trí nhớ dài hạn.",
                "duration_seconds": 35,
            },
        },
    )
    client.post(f"/api/v1/channels/{ch_id}/analysis-runs", headers={"Idempotency-Key": "dna-05"}, json={})
    container.worker.run_once()
    v1_id = client.get(f"/api/v1/channels/{ch_id}/skill-versions").json()["skill_versions"][0]["id"]
    client.post(f"/api/v1/skill-versions/{v1_id}/approve", json={"expected_version": 1})
    return container, client, ch_id, v1_id


def test_ac_s5_01_02_03_research_dedup_opportunity_score_and_strategy_rollback(tmp_path: Path) -> None:
    """Covers AC-S5-01 (dedup & rights check), AC-S5-02 (explainable missing data score), AC-S5-03 (strategy v1->v2->v3 rollback & calendar project)."""
    _, client, ch_id, v1_id = _setup_channel_with_approved_skill(tmp_path)

    # AC-S5-01: Invalid rights_basis rejected with 422
    bad_res = client.post(
        f"/api/v1/channels/{ch_id}/research-runs",
        json={
            "items": [
                {
                    "source_ref": "https://youtube.com/shorts/scraped_illegal",
                    "rights_basis": "unauthorized_scraper",
                    "observed_at": "2026-12-06T08:00:00Z",
                }
            ]
        },
    )
    assert bad_res.status_code == 422
    assert bad_res.json()["error"]["code"] == "invalid_research_rights_basis"

    # AC-S5-01 & AC-S5-02: Duplicate item in same run deduplicated to 1 record; missing recent_momentum lowers confidence!
    ok_res = client.post(
        f"/api/v1/channels/{ch_id}/research-runs",
        json={
            "items": [
                {
                    "source_ref": "https://youtube.com/shorts/ref_abc/",
                    "external_item_id": "vid_abc",
                    "rights_basis": "operator_curated_dataset",
                    "observed_at": "2026-12-06T08:00:00Z",
                    "title": "Phương pháp Feynman trong 45s",
                    "components": {
                        "audience_fit": 90.0,
                        "recent_momentum": None,
                        "competition_gap": 80.0,
                        "production_feasibility": 85.0,
                    },
                },
                {
                    "source_ref": "https://youtube.com/shorts/ref_abc",
                    "external_item_id": "VID_ABC",
                    "rights_basis": "operator_curated_dataset",
                    "observed_at": "2026-12-06T08:05:00Z",
                    "title": "Bản trùng lặp",
                },
            ]
        },
    )
    assert ok_res.status_code == 201
    res_body = ok_res.json()
    assert res_body["inserted_count"] == 1
    assert res_body["deduplicated_count"] == 1
    score = res_body["findings"][0]["score"]
    assert score["weights_version"] == "1.0.0"
    assert score["missing_components"] == ["recent_momentum"]
    assert score["breakdown"]["recent_momentum"]["status"] == "missing"
    assert score["breakdown"]["recent_momentum"]["raw_score"] is None
    assert score["confidence"] == "medium"

    # AC-S5-03: Strategy v1 approved -> v2 approved -> rollback to v1 rules via v3 + create project from calendar
    st_v1 = client.post(
        f"/api/v1/channels/{ch_id}/strategy-versions",
        json={
            "rules": {
                "content_pillars": ["Ghi nhớ ngắt quãng", "Đọc hiểu chủ động"],
                "target_cadence_per_week": 3,
            }
        },
    ).json()
    assert st_v1["version"] == 1
    assert client.post(f"/api/v1/strategy-versions/{st_v1['id']}/approve").json()["status"] == "approved"

    st_v2 = client.post(
        f"/api/v1/channels/{ch_id}/strategy-versions",
        json={
            "rules": {
                "content_pillars": ["Luyện thi cấp tốc"],
                "target_cadence_per_week": 5,
            }
        },
    ).json()
    assert st_v2["version"] == 2
    assert client.post(f"/api/v1/strategy-versions/{st_v2['id']}/approve").json()["status"] == "approved"

    # Rollback to v1 by cloning v1 into v3 and approving v3 (immutable history preserved!)
    st_v3 = client.post(
        f"/api/v1/channels/{ch_id}/strategy-versions",
        json={"clone_from_version_id": st_v1["id"]},
    ).json()
    assert st_v3["version"] == 3
    assert st_v3["rules"]["content_pillars"] == ["Ghi nhớ ngắt quãng", "Đọc hiểu chủ động"]
    assert client.post(f"/api/v1/strategy-versions/{st_v3['id']}/approve").json()["status"] == "approved"

    all_st = client.get(f"/api/v1/channels/{ch_id}/strategy-versions").json()["strategy_versions"]
    statuses = {s["version"]: s["status"] for s in all_st}
    assert statuses == {1: "retired", 2: "retired", 3: "approved"}

    # Schedule calendar entry & convert into VideoProject bound to approved ChannelSkill v1
    cal = client.post(
        f"/api/v1/strategy-versions/{st_v3['id']}/calendar-entries",
        json={"topic": "Ứng dụng Active Recall vào đọc sách chuyên ngành", "planned_at": "2026-12-10"},
    ).json()
    created_proj = client.post(f"/api/v1/calendar-entries/{cal['id']}/create-project").json()
    assert created_proj["skill_version_id"] == v1_id
    assert "Active Recall" in created_proj["topic"]


def test_ac_s5_04_05_analytics_missing_not_zero_cohort_separation_and_draft_only_learning(tmp_path: Path) -> None:
    """Covers AC-S5-04 (missing != 0) and AC-S5-05 (cohort separation + accept creates draft without changing active approved skill)."""
    _, client, ch_id, v1_id = _setup_channel_with_approved_skill(tmp_path)

    p_mature = client.post(
        "/api/v1/projects",
        json={"channel_id": ch_id, "skill_version_id": v1_id, "topic": "Bài đã đủ 48h tuổi mẫu"},
    ).json()
    p_fresh = client.post(
        "/api/v1/projects",
        json={"channel_id": ch_id, "skill_version_id": v1_id, "topic": "Bài vừa đăng 2 giờ trước"},
    ).json()

    # AC-S5-04: Mature post (48h) has views=1200, average_view_percentage=62.5, impressions_ctr=missing (NULL!)
    sync_1 = client.post(
        f"/api/v1/projects/{p_mature['id']}/analytics-snapshots",
        json={
            "external_post_id": "yt_mature_1",
            "age_hours": 48,
            "source": "manual_import",
            "collected_at": "2026-12-06T12:00:00Z",
            "metrics": [
                {"metric_name": "views", "availability": "available", "value": 1200},
                {"metric_name": "average_view_percentage", "availability": "available", "value": 62.5},
                {"metric_name": "impressions_ctr", "availability": "missing", "value": None},
            ],
        },
    )
    assert sync_1.status_code == 201
    cohort_48h = sync_1.json()["cohort_summary"]["window_24h_72h"]
    assert cohort_48h["views"]["mean"] == 1200.0
    # Crucial AC-S5-04 check: missing impressions_ctr has mean=None & sample_size_n=0, NEVER 0.0%!
    assert cohort_48h["impressions_ctr"]["sample_size_n"] == 0
    assert cohort_48h["impressions_ctr"]["mean"] is None
    assert cohort_48h["impressions_ctr"]["missing_count"] == 1

    # Fresh 2h post (immature cohort under_24h_immature) has huge spike views=99999 -> must NOT distort 48h cohort!
    client.post(
        f"/api/v1/projects/{p_fresh['id']}/analytics-snapshots",
        json={
            "external_post_id": "yt_fresh_2h",
            "age_hours": 2,
            "source": "manual_import",
            "collected_at": "2026-12-06T12:05:00Z",
            "metrics": [
                {"metric_name": "views", "availability": "available", "value": 99999},
            ],
        },
    )

    # AC-S5-05: Run learning -> separates cohorts, marks small sample n=1 as confidence='low' hypothesis
    learn_resp = client.post(f"/api/v1/channels/{ch_id}/learning-runs")
    assert learn_resp.status_code == 201
    recs = learn_resp.json()["recommendations"]
    assert len(recs) == 1
    rec = recs[0]
    assert rec["confidence"] == "low"
    assert rec["evidence"]["cohort_window"] == "window_24h_72h"
    assert rec["evidence"]["excluded_immature_posts_under_24h"] == 1
    assert rec["evidence"]["metrics_snapshot"]["views"]["mean"] == 1200.0

    # Accept recommendation -> creates ChannelSkill v2 in 'draft' status ONLY; v1 stays active approved skill!
    dec_resp = client.post(
        f"/api/v1/recommendations/{rec['id']}/decision",
        json={"decision": "accept_as_draft"},
    )
    assert dec_resp.status_code == 200
    draft_skill = dec_resp.json()["created_skill_draft"]
    assert draft_skill["version"] == 2
    assert draft_skill["status"] == "draft"

    ch_after = client.get(f"/api/v1/channels/{ch_id}").json()
    assert ch_after["latest_approved_skill"]["id"] == v1_id
    assert ch_after["latest_approved_skill"]["version"] == 1
