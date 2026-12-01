"""修订对比后的消费接管单。

从修订对比入口（``compare``）出发，对已经签发的训练切片做行级交接：
撤回（withdraw）、沿用（retain）、新版接替（replace）。裁决规则：

* 修订版未签发（hold-snapshot）——换版失败，保留旧版，旧版一行不撤；
* 旧版未签发而修订版签发——首次登记，没有可撤回的旧版；
* 两版校验和一致——沿用旧版，跨观察窗的晚到领取只做拒收登记；
* 差异只落在训练侧——局部接管，允许在已开跑的训练上打补丁；
* 差异触及验证侧——整版换版，禁止只补差异，避免两版同时有效。

修订后补录、晚到且跨过观察窗的领取记录只进入拒收清单，不能把已签的
零标签翻成正例（窗口末日可领取，超窗事件不参与标签编码）。

同一修订重跑不新增接管记录：接管单号由两份源单据的摘要派生，天然幂等。
"""

from .donation_samples.algorithm import snapshot_checksum
from .receipt import digest
from .workflow import run

PICKUP_LABELS_STAGE = "pickup_labels"

# 修订版无法签发：换版失败，旧版继续有效。
BLOCKED_KEEP_ACTIVE = "blocked-keep-active"
# 旧版本来就没有签发：首次登记，不存在撤回动作。
REGISTER_VERSION = "register-version"
# 两版快照一致：沿用旧版，拒收的晚到领取仅作登记。
RETAIN_VERSION = "retain-version"
# 差异仅限训练侧：局部接管，允许只打差异补丁。
LOCAL_TAKEOVER = "local-takeover"
# 差异触及验证侧：整版换版，旧版停用后新版整体生效。
FULL_VERSION_SWITCH = "full-version-switch"


def _stage_data(receipt, stage):
    for record in receipt["stages"]:
        if record["stage"] == stage:
            return record["data"]
    raise KeyError(stage)


def _index_signed_rows(handoff):
    rows = {}
    for partition in ("training", "validation"):
        for row in handoff[partition]:
            rows[row["id"]] = (partition, row)
    return rows


def _late_pickups(original, amendment, baseline, revised):
    """找出修订后补录、且晚到跨过观察窗的领取。

    窗口末日（曝光日 + window）仍可领取，严格晚于该日的领取事件不参与
    标签编码；这里仅登记已签标签曝光上的超窗领取，并核对零标签没有被
    翻成正例。未成熟曝光尚无已签标签，不在本清单内。
    """
    window = amendment["window"]
    revised_labels = _stage_data(revised, PICKUP_LABELS_STAGE)
    baseline_labels = _stage_data(baseline, PICKUP_LABELS_STAGE)
    featured = {row["id"]: row for row in revised_labels["labeled"]}
    baseline_labeled = {row["id"]: row for row in baseline_labels["labeled"]}
    original_events = {
        (event["exposure"], event["day"]) for event in original.get("pickups", [])
    }
    seen, late = set(), []
    for event in sorted(amendment.get("pickups", []), key=lambda e: (e["day"], e["exposure"])):
        key = (event["exposure"], event["day"])
        if key in seen:
            continue
        seen.add(key)
        # 只登记修订后补录的领取；原单已有的事件由基线裁决负责。
        if key in original_events:
            continue
        row = featured.get(event["exposure"])
        if row is None:
            # 未匹配上已签曝光（未成熟或未观测），由各阶段隔离规则处理。
            continue
        observe_due = row["day"] + window
        if event["day"] <= observe_due:
            continue
        prior = baseline_labeled.get(event["exposure"])
        late.append(
            {
                "exposure": event["exposure"],
                "pickup_day": event["day"],
                "observe_due": observe_due,
                "backfilled": True,
                "signed_label": row["label"],
                "baseline_label": prior["label"] if prior else None,
            }
        )
    positive_flips = [
        item
        for item in late
        if item["baseline_label"] == 0 and item["signed_label"] == 1
    ]
    return late, positive_flips


def _row_entries(baseline_rows, revised_rows, embargo_rows):
    """按曝光 id 生成撤回/沿用/接替三类行级交接条目。

    进入冷却隔离（embargo）的行不再属于已签发快照，按撤回处理并标注去向；
    改变分区的接替行记录 from/to。
    """
    embargo = set(embargo_rows)
    withdrawn, retained, replaced = [], [], []
    all_ids = sorted(set(baseline_rows) | set(revised_rows))
    for exposure_id in all_ids:
        old = baseline_rows.get(exposure_id)
        new = revised_rows.get(exposure_id)
        if old is not None and new is None:
            partition, before = old
            entry = {
                "id": exposure_id,
                "partition": partition,
                "before": before,
                "after": None,
                "changed_fields": [],
            }
            if exposure_id in embargo:
                entry["moved_to"] = "embargo"
            withdrawn.append(entry)
            continue
        if old is None and new is not None:
            partition, after = new
            replaced.append(
                {
                    "id": exposure_id,
                    "partition": partition,
                    "before": None,
                    "after": after,
                    "changed_fields": sorted(after.keys() - {"id"}),
                }
            )
            continue
        old_partition, before = old
        new_partition, after = new
        changed_fields = sorted(
            key
            for key in set(before) | set(after)
            if key != "id" and before.get(key) != after.get(key)
        )
        entry = {
            "id": exposure_id,
            "partition": new_partition,
            "before": before,
            "after": after,
            "changed_fields": changed_fields,
        }
        if not changed_fields and old_partition == new_partition:
            retained.append(entry)
        else:
            if old_partition != new_partition:
                entry["partition_change"] = {
                    "from": old_partition,
                    "to": new_partition,
                }
            replaced.append(entry)
    return withdrawn, retained, replaced


def build_takeover_order(original: dict, amendment: dict) -> dict:
    baseline, revised = run(original), run(amendment)
    return _order_from_receipts(original, amendment, baseline, revised)


def _order_from_receipts(original, amendment, baseline, revised) -> dict:
    before, after = baseline["result"], revised["result"]
    old_handoff, new_handoff = before["handoff"], after["handoff"]
    late_pickups, positive_flips = _late_pickups(
        original, amendment, baseline, revised
    )
    order_id = digest(
        {
            "baseline_source": baseline["source_sha256"],
            "amendment_source": revised["source_sha256"],
        }
    )
    header = {
        "takeover_id": order_id,
        "baseline_source_sha256": baseline["source_sha256"],
        "amendment_source_sha256": revised["source_sha256"],
        "baseline_checksum": old_handoff["checksum"],
        "replacement_checksum": new_handoff["checksum"],
        "rejected_late_pickups": late_pickups,
        "late_pickup_positive_flips": positive_flips,
        "signed_label_flipped_to_positive": bool(positive_flips),
    }

    revised_signed = after["decision"] == "sign-snapshot"
    baseline_signed = before["decision"] == "sign-snapshot"

    # 换版失败：修订版未签发，旧版整版保留，不撤回任何已交付行。
    if not revised_signed:
        baseline_rows = _index_signed_rows(old_handoff)
        retained = [
            {
                "id": exposure_id,
                "partition": partition,
                "before": row,
                "after": row,
                "changed_fields": [],
            }
            for exposure_id, (partition, row) in sorted(baseline_rows.items())
        ]
        return header | {
            "mode": BLOCKED_KEEP_ACTIVE,
            "diff_patch_allowed": False,
            "blocked_reason": after["reason"],
            "withdrawn": [],
            "retained": retained,
            "replaced": [],
            "effective_checksum": old_handoff["checksum"],
            "summary": _summary([], retained, [], late_pickups),
        }

    revised_rows = _index_signed_rows(new_handoff)

    # 首次登记：旧版没有可撤回的已签快照。
    if not baseline_signed:
        replaced = [
            {
                "id": exposure_id,
                "partition": partition,
                "before": None,
                "after": row,
                "changed_fields": sorted(row.keys() - {"id"}),
            }
            for exposure_id, (partition, row) in sorted(revised_rows.items())
        ]
        return header | {
            "mode": REGISTER_VERSION,
            "diff_patch_allowed": False,
            "blocked_reason": None,
            "withdrawn": [],
            "retained": [],
            "replaced": replaced,
            "effective_checksum": new_handoff["checksum"],
            "summary": _summary([], [], replaced, late_pickups),
        }

    withdrawn, retained, replaced = _row_entries(
        _index_signed_rows(old_handoff),
        revised_rows,
        _stage_data(revised, "warehouse_split")["embargo_rows"],
    )

    # 两版完全一致：沿用旧版；晚到领取只登记拒收，不触发换版。
    if old_handoff["checksum"] == new_handoff["checksum"]:
        mode, patch_allowed = RETAIN_VERSION, False
    else:
        eval_ids = {
            *(row["id"] for row in old_handoff["validation"]),
            *(row["id"] for row in new_handoff["validation"]),
        }
        touched = {entry["id"] for entry in withdrawn} | {
            entry["id"] for entry in replaced
        }
        if touched & eval_ids:
            # 差异跨到验证侧：只补差异会让两版同时有效，必须整版换版。
            mode, patch_allowed = FULL_VERSION_SWITCH, False
        else:
            # 差异只在训练侧：少撤样本，局部接管，允许打补丁。
            mode, patch_allowed = LOCAL_TAKEOVER, True

    return header | {
        "mode": mode,
        "diff_patch_allowed": patch_allowed,
        "blocked_reason": None,
        "withdrawn": withdrawn,
        "retained": retained,
        "replaced": replaced,
        "effective_checksum": new_handoff["checksum"],
        "summary": _summary(withdrawn, retained, replaced, late_pickups),
    }


def _summary(withdrawn, retained, replaced, late_pickups) -> dict:
    return {
        "withdrawn_count": len(withdrawn),
        "retained_count": len(retained),
        "replaced_count": len(replaced),
        "introduced_count": sum(entry["before"] is None for entry in replaced),
        "rejected_late_pickup_count": len(late_pickups),
    }


def read_effective_snapshot(order: dict) -> dict:
    """仅凭接管单读取消费者最终应使用的快照并重算摘要对账。

    单子里的沿用行与接替行（after 非空）构成有效快照，撤回行不贡献样本。
    重算的校验和必须等于接管单声明的 effective_checksum。
    """
    training, validation = [], []
    for entry in [*order["retained"], *order["replaced"]]:
        row = entry["after"]
        if row is None:
            continue
        {"training": training, "validation": validation}[entry["partition"]].append(row)
    training.sort(key=lambda row: (row["day"], row["id"]))
    validation.sort(key=lambda row: (row["day"], row["id"]))
    checksum = snapshot_checksum(training, validation)
    effective = order["effective_checksum"]
    return {
        "mode": order["mode"],
        "training": training,
        "validation": validation,
        "checksum": checksum,
        "effective_checksum": effective,
        "checksum_matches_order": checksum == effective,
        "rejected_late_pickups": order["rejected_late_pickups"],
    }
