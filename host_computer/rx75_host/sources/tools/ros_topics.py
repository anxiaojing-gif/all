from numbers import Integral

from ...models import HAND_AXES, GripperPosition, HandForceMillinewtons, HandHealth, HandPosition, ToolHealth


ROS_TOPICS_BACKEND = "ros2_topics"


def _raw_int(value):
    if not isinstance(value, Integral) or isinstance(value, bool):
        raise ValueError("末端反馈须为 64 位整数")
    result = int(value)
    if not -(2**63) <= result < 2**63:
        raise ValueError("末端反馈超出 64 位整数范围")
    return result


def gripper_position(position):
    if not 0 <= _raw_int(position) <= 1000:
        raise ValueError("夹爪位置超出 0～1000")
    return (GripperPosition(position),)


def gripper_state(state):
    return (ToolHealth(raw_codes=(), axis_states=(_raw_int(state),)),)


def hand_status(angles, positions, states, error, forces=None, *, force_enabled):
    def axes(values):
        result = tuple(_raw_int(value) for value in values)
        if len(result) != len(HAND_AXES):
            raise ValueError("灵巧手反馈须包含六个通道")
        return result

    feedback = [HandPosition(axes(angles), axes(positions))]
    if force_enabled:
        feedback.append(HandForceMillinewtons(axes(forces)))
    feedback.append(HandHealth(raw_codes=(), axis_states=axes(states), device_fault_code=_raw_int(error)))
    return feedback
