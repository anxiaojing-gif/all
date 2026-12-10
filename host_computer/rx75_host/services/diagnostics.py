# 根据反馈超时、厂家故障码和关节位置判定机械臂告警。

def evaluate_faults(streams, settings, previous):
    faults = {}

    def add(code, detail, raw_codes=()):
        faults[code] = {"code": code, "detail": detail, "raw_codes": raw_codes}

    if streams["joints"]["status"] == "stale":
        add("ARM-001", "关节反馈接收超时")
    if streams["wrench"]["status"] == "stale":
        add("FT-001", "六维力反馈接收超时")
    if any(streams[name]["status"] == "stale" for name in ("joint_errors", "arm_errors")):
        add("ARM-006", "厂家故障状态接收超时")

    for stream, code in (("joint_errors", "ARM-004"), ("arm_errors", "ARM-005")):
        state = streams[stream]
        if state["status"] != "valid":
            if code in previous:
                faults[code] = previous[code]
            continue
        raw_codes = tuple(code for code in state["values"] if code)
        if raw_codes:
            if stream == "joint_errors":
                axes = ", ".join(f"J{i}: 0x{code:X}" for i, code in enumerate(state["values"], 1) if code)
                add(code, f"厂家关节故障 {axes}", raw_codes)
            else:
                add(code, "厂家整臂故障", raw_codes)

    limits = settings.get("limits_rad")
    if limits is not None:
        if streams["joints"]["status"] == "valid":
            outside = []
            near = []
            for i, (angle, (lower, upper)) in enumerate(zip(streams["joints"]["values"], limits), 1):
                margin = min(angle - lower, upper - angle)
                if margin < 0:
                    outside.append(f"J{i}")
                elif margin <= settings["limit_margin_rad"]:
                    near.append(f"J{i}")
            if near:
                add("ARM-002", f"{', '.join(near)} 接近配置限位")
            if outside:
                add("ARM-003", f"{', '.join(outside)} 超出配置限位")
        else:
            for code in ("ARM-002", "ARM-003"):
                if code in previous:
                    faults[code] = previous[code]
    return faults
