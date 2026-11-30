from pathlib import Path
import json
import os

SCENARIOS = {"regular": "pantry_pit.json", "exception": "pantry_pit_exception.json"}
LOCAL_CASES = Path(__file__).resolve().parents[2] / "sample_data"
MAX_DOCUMENT_CHARS = 1_000_000


class DocumentError(ValueError):
    """业务文件格式错误。"""


def unique_pairs(fields):
    if len(data := dict(fields)) != len(fields):
        raise DocumentError("重复字段")
    return data


def reject_nonfinite(value):
    raise DocumentError(f"无效数值 {value}")


def read_stream(stream):
    content = stream.read(MAX_DOCUMENT_CHARS + 1)
    if len(content) > MAX_DOCUMENT_CHARS:
        raise DocumentError("单据超过允许大小")
    try:
        data = json.loads(
            content, object_pairs_hook=unique_pairs, parse_constant=reject_nonfinite
        )
    except (json.JSONDecodeError, RecursionError) as exc:
        raise DocumentError("无法读取 JSON 单据") from exc
    if not isinstance(data, dict):
        raise DocumentError("单据根节点应为对象")
    return data


def read_file(path: Path):
    try:
        with path.open(encoding="utf-8-sig") as incoming:
            return read_stream(incoming)
    except (OSError, UnicodeError) as exc:
        raise DocumentError(f"无法读取 {path.name}") from exc


def read_scenario(name):
    filename = SCENARIOS.get(name)
    if filename is None:
        raise DocumentError(f"找不到业务单据 {name}")
    sample_dir = Path(os.environ.get("CASE_DATA_DIR") or LOCAL_CASES)
    return read_file(sample_dir / filename)
