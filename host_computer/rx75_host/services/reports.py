from dataclasses import asdict, is_dataclass
from datetime import datetime
import json

from .recording import atomic_output


def _convert_dataclass(obj):
    if is_dataclass(obj) and not isinstance(obj, type):
        return asdict(obj)
    raise TypeError(f"Unsupported report value: {type(obj).__name__}")


def _export_json(path, document):
    with atomic_output(path, encoding="utf-8") as file:
        json.dump(document, file, ensure_ascii=False, indent=2, default=_convert_dataclass, allow_nan=False)
        file.write("\n")


def export_configuration(path, settings):
    config = {key: value for key, value in settings.items() if key != "scenario"}
    _export_json(path, config)


def export_report(path, snapshot, display_statistics, receive_rates):
    _export_json(path, {
        "format_version": 1,
        "captured_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "snapshot": snapshot,
        "receive_rates_hz": receive_rates,
        "display_latency": {
            "scope": "上位机收到有效数据至界面绘制",
            "unit": "ms",
            "statistics": display_statistics,
        },
    })
