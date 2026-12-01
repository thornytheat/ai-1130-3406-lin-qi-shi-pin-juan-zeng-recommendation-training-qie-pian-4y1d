from copy import deepcopy

import pytest

from pantry_pit.comparison import compare
from pantry_pit.documents import read_scenario
from pantry_pit.takeover import (
    build_takeover_order,
    read_effective_snapshot,
)
from pantry_pit.workflow import run


@pytest.fixture
def base():
    return deepcopy(read_scenario("regular"))


def amended(base, **changes):
    document = deepcopy(base)
    document.update(changes)
    return document


def index(order, bucket):
    return {entry["id"]: entry for entry in order[bucket]}


# ---------------------------------------------------------------------------
# 修订后补录、晚到且跨过观察窗的领取，不能把已签标签变成正例
# ---------------------------------------------------------------------------


def test_late_pickup_beyond_window_is_rejected_and_keeps_signed_zero_label(base):
    # S2 在 day13 曝光，window=4，末日 17；day18 与 day20 均严格跨窗。
    document = amended(
        base,
        pickups=[
            {"exposure": "S1", "day": 9},
            {"exposure": "S2", "day": 18},
            {"exposure": "S2", "day": 20},
        ],
    )
    order = build_takeover_order(base, document)
    rejected = order["rejected_late_pickups"]
    # day18 原单已有，只有 day20 是修订后补录的晚到领取。
    assert [item["exposure"] for item in rejected] == ["S2"]
    assert [item["pickup_day"] for item in rejected] == [20]
    assert rejected[0]["observe_due"] == 17
    assert all(item["backfilled"] for item in rejected)
    assert all(item["signed_label"] == 0 for item in rejected)
    # 已签零标签没有被晚到领取翻成正例。
    assert order["signed_label_flipped_to_positive"] is False
    assert order["late_pickup_positive_flips"] == []
    revised = run(document)["result"]
    s2 = next(row for row in revised["handoff"]["validation"] if row["id"] == "S2")
    assert s2["label"] == 0
    assert s2["label_day"] is None


def test_late_pickup_only_order_retains_version_and_touches_no_rows(base):
    document = amended(
        base, pickups=base["pickups"] + [{"exposure": "S2", "day": 19}]
    )
    order = build_takeover_order(base, document)
    assert order["mode"] == "retain-version"
    assert order["diff_patch_allowed"] is False
    assert order["summary"] == {
        "withdrawn_count": 0,
        "retained_count": 3,
        "replaced_count": 0,
        "introduced_count": 0,
        "rejected_late_pickup_count": 1,
    }
    assert set(index(order, "retained")) == {"S1", "S2", "S3"}
    assert order["effective_checksum"] == order["baseline_checksum"]
    # 同一修订重跑不新增接管记录：单号与单子内容完全一致。
    rerun = build_takeover_order(deepcopy(base), deepcopy(document))
    assert rerun == order
    assert rerun["takeover_id"] == order["takeover_id"]


def test_in_window_backfill_is_accepted_and_corrects_the_training_label(base):
    # 窗内补录（末日当天可领取）：S1 day5 曝光，day9 是窗口末日，补录 day8。
    # 同时保留原单已有的 S2 day18（它不是本次补录，不进拒收清单）。
    document = amended(
        base,
        pickups=[
            {"exposure": "S1", "day": 8},
            {"exposure": "S1", "day": 9},
            {"exposure": "S2", "day": 18},
        ],
    )
    order = build_takeover_order(base, document)
    assert order["rejected_late_pickups"] == []
    rows = index(order, "replaced")
    assert set(rows) == {"S1"}
    s1 = rows["S1"]
    assert s1["partition"] == "training"
    assert s1["before"]["label"] == 1
    assert s1["after"]["label"] == 1
    assert s1["after"]["label_day"] == 8
    assert s1["changed_fields"] == ["label_day"]


# ---------------------------------------------------------------------------
# 局部接管：差异只落在训练侧，少撤样本，允许只补差异
# ---------------------------------------------------------------------------


def test_training_only_change_is_a_local_takeover_with_patch(base):
    # 新增一个落在训练分区的曝光 S4（day6 + window4 = 10 < split_day12），
    # 验证侧 S2/S3 完全不动：差异只在训练侧，局部接管、允许打补丁。
    document = amended(
        base,
        exposures=base["exposures"]
        + [{"id": "S4", "lot": "P-11", "day": 6, "center": "East"}],
        snapshots=base["snapshots"]
        + [{"lot": "P-11", "effective": 6, "known": 6, "units": 5}],
        pickups=base["pickups"] + [{"exposure": "S4", "day": 8}],
    )
    order = build_takeover_order(base, document)
    assert order["mode"] == "local-takeover"
    assert order["diff_patch_allowed"] is True
    rows = index(order, "replaced")
    assert set(rows) == {"S4"}
    s4 = rows["S4"]
    assert s4["before"] is None
    assert s4["partition"] == "training"
    assert s4["after"]["label"] == 1
    assert s4["after"]["label_day"] == 8
    assert order["summary"]["introduced_count"] == 1
    # 原有三行（含验证侧）原样沿用，一行不撤，少打扰已开始的训练。
    assert set(index(order, "retained")) == {"S1", "S2", "S3"}
    assert order["withdrawn"] == []
    effective = read_effective_snapshot(order)
    assert effective["checksum_matches_order"] is True
    assert {row["id"] for row in effective["training"]} == {"S1", "S4"}
    assert {row["id"] for row in effective["validation"]} == {"S2", "S3"}


# ---------------------------------------------------------------------------
# 整版换版：差异跨到验证侧，禁止只补差异，避免两版同时有效
# ---------------------------------------------------------------------------


def test_embargo_only_change_keeps_the_signed_version(base):
    # split_day=10：S1(day5, window4) 末日 9 < 10 仍在训练，S2/S3 仍在验证；
    # 仅冷却隔离清单变化，已签发快照校验和不变，继续沿用旧版。
    document = amended(base, split_day=10)
    order = build_takeover_order(base, document)
    assert order["mode"] == "retain-version"
    assert order["diff_patch_allowed"] is False
    assert order["withdrawn"] == []
    assert order["replaced"] == []
    assert set(index(order, "retained")) == {"S1", "S2", "S3"}
    assert order["effective_checksum"] == order["baseline_checksum"]
    assert order["replacement_checksum"] == order["baseline_checksum"]


def test_validation_row_withdrawn_into_embargo_forces_full_version_switch(base):
    # split_day=14：S2(day13) 末日 17 >= 14，进入冷却隔离并从验证快照撤回；
    # 差异触及验证侧，必须整版换版。
    document = amended(base, split_day=14)
    order = build_takeover_order(base, document)
    assert order["mode"] == "full-version-switch"
    assert order["diff_patch_allowed"] is False
    gone = index(order, "withdrawn")
    assert set(gone) == {"S2"}
    assert gone["S2"]["after"] is None
    assert gone["S2"]["partition"] == "validation"
    assert gone["S2"]["moved_to"] == "embargo"
    assert set(index(order, "retained")) == {"S1", "S3"}


def test_validation_label_correction_forces_full_version_switch(base):
    # 给验证侧 S2 补一个窗内领取（day15 <= 末日17），验证标签 0 -> 1。
    document = amended(
        base,
        pickups=base["pickups"] + [{"exposure": "S2", "day": 15}],
    )
    order = build_takeover_order(base, document)
    assert order["mode"] == "full-version-switch"
    assert order["diff_patch_allowed"] is False
    rows = index(order, "replaced")
    assert rows["S2"]["before"]["label"] == 0
    assert rows["S2"]["after"]["label"] == 1
    assert order["rejected_late_pickups"] == []


def test_withdrawn_row_is_listed_when_it_leaves_the_signed_snapshot(base):
    document = amended(base, split_day=14)
    order = build_takeover_order(base, document)
    gone = index(order, "withdrawn")
    assert set(gone) == {"S2"}
    assert gone["S2"]["after"] is None
    assert gone["S2"]["partition"] == "validation"
    assert gone["S2"]["moved_to"] == "embargo"


# ---------------------------------------------------------------------------
# 换版失败保留旧版；首次登记
# ---------------------------------------------------------------------------


def test_failed_switch_keeps_the_active_version_and_withdraws_nothing(base):
    # 水位退回 11：验证样本全部未成熟，修订版无法签发。
    document = amended(base, watermark=11)
    order = build_takeover_order(base, document)
    assert order["mode"] == "blocked-keep-active"
    assert order["diff_patch_allowed"] is False
    assert order["blocked_reason"] == "partition-empty"
    assert order["replacement_checksum"] is None
    assert order["effective_checksum"] == order["baseline_checksum"]
    assert order["withdrawn"] == []
    assert order["replaced"] == []
    assert set(index(order, "retained")) == {"S1", "S2", "S3"}
    effective = read_effective_snapshot(order)
    assert effective["checksum_matches_order"] is True
    assert effective["checksum"] == order["baseline_checksum"]


def test_first_signing_registers_a_version_without_withdrawals(exception_case):
    # exception 样例未签发（hold-snapshot），推进水位后首次签发。
    document = amended(exception_case, watermark=21)
    order = build_takeover_order(exception_case, document)
    assert order["mode"] == "register-version"
    assert order["baseline_checksum"] is None
    assert order["replacement_checksum"]
    assert order["withdrawn"] == []
    assert order["retained"] == []
    assert order["summary"]["introduced_count"] == 3
    assert all(entry["before"] is None for entry in order["replaced"])


# ---------------------------------------------------------------------------
# 用接管单读取最终结果
# ---------------------------------------------------------------------------


def test_effective_snapshot_rebuilds_the_revised_snapshot_for_each_mode(base):
    cases = [
        amended(
            base,
            pickups=base["pickups"] + [{"exposure": "S2", "day": 19}],
        ),
        amended(
            base,
            exposures=base["exposures"]
            + [{"id": "S4", "lot": "P-11", "day": 6, "center": "East"}],
            snapshots=base["snapshots"]
            + [{"lot": "P-11", "effective": 6, "known": 6, "units": 5}],
            pickups=base["pickups"] + [{"exposure": "S4", "day": 8}],
        ),
        amended(base, split_day=14),
    ]
    for document in cases:
        order = build_takeover_order(base, document)
        effective = read_effective_snapshot(order)
        assert effective["checksum_matches_order"] is True
        revised = run(document)["result"]["handoff"]
        if order["mode"] == "blocked-keep-active":
            expected = run(base)["result"]["handoff"]
        else:
            expected = revised
        assert effective["training"] == expected["training"]
        assert effective["validation"] == expected["validation"]
        assert effective["checksum"] == expected["checksum"]


def test_effective_snapshot_excludes_withdrawn_rows(base):
    document = amended(base, split_day=14)
    order = build_takeover_order(base, document)
    effective = read_effective_snapshot(order)
    assert {row["id"] for row in effective["validation"]} == {"S3"}
    assert {row["id"] for row in effective["training"]} == {"S1"}


# ---------------------------------------------------------------------------
# 修订对比入口与接口集成
# ---------------------------------------------------------------------------


def test_compare_entry_carries_the_takeover_order(base):
    document = amended(base, split_day=14)
    report = compare(base, document)
    assert report["takeover"] == build_takeover_order(base, document)
    # 原有对比字段保持不变。
    assert report["first_changed_stage"] == report["changes"][0]["stage"]
    assert report["decisions_differ"] is False


def test_identical_documents_keep_version_without_takeover_rows(base):
    order = build_takeover_order(base, deepcopy(base))
    assert order["mode"] == "retain-version"
    assert order["withdrawn"] == []
    assert order["replaced"] == []
    assert len(order["retained"]) == 3
    assert order["rejected_late_pickups"] == []


def test_repeated_log_rows_do_not_duplicate_late_pickup_entries(base):
    # 补录两条完全相同的跨窗领取，拒收清单只登记一次。
    document = amended(
        base,
        pickups=base["pickups"]
        + [
            {"exposure": "S2", "day": 20},
            {"exposure": "S2", "day": 20},
        ],
    )
    order = build_takeover_order(base, document)
    assert len(order["rejected_late_pickups"]) == 1
    assert order["rejected_late_pickups"][0]["pickup_day"] == 20


def test_compare_http_endpoint_returns_takeover_order(client, base):
    document = amended(base, split_day=14)
    response = client.post(
        "/api/compare", json={"original": base, "amendment": document}
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["takeover"]["mode"] == "full-version-switch"
    assert payload["takeover"]["diff_patch_allowed"] is False
