# rm_panel_control

面板控件 C++ 服务包。它通过外部 `rm_driver` 提供的 MoveJ 话题和 DM 夹爪服务执行完整面板流程。

## 接口

- 根级服务：`/execute_control`
- 服务类型：`rm_panel_control/srv/ExecuteControl`
- 计划话题：`/panel_control/command_plan`
- 服务节点：`/panel_control`

## 离线预览计划

构建 `qudong` 后，在终端 A 启动服务。示例使用独立的 ROS 域 `77`。

```bash
cd ~/projects/rx75-manager/qudong
export ROS_DOMAIN_ID=77
source ros-env.bash
ros2 launch rm_panel_control panel_control.launch.py
```

在终端 B 加载同一环境，用 CLI 预览 `toggle4` 从 `up` 到 `down` 的步骤。

```bash
cd ~/projects/rx75-manager/qudong
export ROS_DOMAIN_ID=77
source ros-env.bash
ros2 run rm_panel_control panel_control_cli toggle4 up down
```

等价的服务请求可以显式使用 `execute: false`。

```bash
ros2 service call /execute_control rm_panel_control/srv/ExecuteControl \
  "{control_name: 'toggle4', current_state: 'up', target_state: 'down', execute: false}"
```

预览成功时返回 `success: true` 和 `Dry run: plan generated`，并给出步骤列表。查看其他控件、状态机配置和实机调用时，以工作区说明所列的驱动接口和启动顺序为准。 [工作区构建和启动](../../README.md) · [面板控件列表](../../README.md#六控件一览)
