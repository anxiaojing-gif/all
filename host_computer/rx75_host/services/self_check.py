def self_check(mode, streams, faults):
    items = {}
    for stream, fault_codes in (
        ("joints", ("ARM-002", "ARM-003")),
        ("wrench", ()),
        ("joint_errors", ("ARM-004",)),
        ("arm_errors", ("ARM-005",)),
    ):
        status = streams[stream]["status"]
        if any(code in faults for code in fault_codes):
            items[stream] = "fail"
        elif status == "valid":
            items[stream] = "pass" if mode == "simulator" else "unverified"
        else:
            items[stream] = {"waiting": "pending", "stale": "fail", "unsupported": "skipped"}[status]
    if "fail" in items.values():
        summary = "fail"
    elif "pending" in items.values():
        summary = "pending"
    else:
        summary = "pass" if mode == "simulator" else "unverified"
    return summary, items
