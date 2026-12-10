"""Publish normalized feedback under the host's ROS 2 topic names."""

from ..models import GripperPosition, HandForceMillinewtons, HandHealth, HandPosition, TOOL_ARMS
from ..topic_mapping import HOST_NAMESPACE, arm_streams


ARM_TOPICS = {
    "joints": "joint_states",
    "wrench": "wrench",
    "joint_errors": "joint_error_codes",
    "arm_errors": "arm_error_codes",
    "electrical_voltage": "joint_voltage",
    "electrical_current": "joint_current",
    "electrical_temperature": "joint_temperature",
}
TOOL_TOPICS = {
    "left_gripper": {"position": ("gripper/opening_percent",), "health": ("gripper/state",)},
    "right_hand": {
        "position": ("hand/angles_raw", "hand/positions_raw"),
        "health": ("hand/axis_states", "hand/error_code"),
        "force": ("hand/force_mn",),
    },
}


def host_topic(side, name):
    return f"{HOST_NAMESPACE}/{side}/{name}"


class StandardPublisher:
    def __init__(self, node, arms, tools):
        from geometry_msgs.msg import WrenchStamped
        from sensor_msgs.msg import JointState
        from std_msgs.msg import Float64, Float64MultiArray, Int64, Int64MultiArray

        self._arms = arms
        self._channels = {}

        def add(side, name, message_type):
            self._channels[side, name] = (message_type, node.create_publisher(message_type, host_topic(side, name), 1))

        arm_types = {"joints": JointState, "wrench": WrenchStamped,
                     "joint_errors": Int64MultiArray, "arm_errors": Int64MultiArray}
        for side, config in arms.items():
            for stream in arm_streams(config):
                add(side, ARM_TOPICS[stream], arm_types.get(stream, Float64MultiArray))
        tool_types = {"gripper/opening_percent": Float64, "gripper/state": Int64, "hand/error_code": Int64}
        for device_id, config in tools.items():
            for group, names in TOOL_TOPICS[device_id].items():
                if group == "force" and not config["force_enabled"]:
                    continue
                for name in names:
                    add(TOOL_ARMS[device_id], name, tool_types.get(name, Int64MultiArray))

    def publish_arm(self, sample):
        message_type, publisher = self._channels[sample.arm, ARM_TOPICS[sample.stream]]
        message = message_type()
        values = sample.values
        if sample.stream in ("joints", "wrench") and sample.source_stamp_ns is not None:
            message.header.stamp.sec, message.header.stamp.nanosec = divmod(sample.source_stamp_ns, 10**9)
        if sample.stream == "joints":
            message.name = self._arms[sample.arm]["joint_names"]
            message.position = list(values)
        elif sample.stream == "wrench":
            message.header.frame_id = sample.frame
            message.wrench.force.x, message.wrench.force.y, message.wrench.force.z = values[:3]
            message.wrench.torque.x, message.wrench.torque.y, message.wrench.torque.z = values[3:]
        else:
            message.data = list(values)
        publisher.publish(message)

    def publish_tool(self, sample):
        data = sample.data
        if isinstance(data, GripperPosition):
            payloads = (data.opening_percent,)
        elif isinstance(data, HandPosition):
            payloads = (list(data.angles_raw), list(data.positions_raw))
        elif isinstance(data, HandForceMillinewtons):
            payloads = (list(data.values_mn),)
        elif isinstance(data, HandHealth):
            payloads = (list(data.axis_states), data.device_fault_code)
        else:
            payloads = (data.axis_states[0],)
        side = TOOL_ARMS[sample.device_id]
        for name, payload in zip(TOOL_TOPICS[sample.device_id][sample.group], payloads, strict=True):
            message_type, publisher = self._channels[side, name]
            publisher.publish(message_type(data=payload))
