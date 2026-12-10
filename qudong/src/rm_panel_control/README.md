# rm_panel_control

面板控件 C++ 服务包。它通过外部 `rm_driver` 提供的 MoveJ 话题和 DM 夹爪服务执行完整面板流程。

## 接口

- 根级服务：`/execute_control`
- 服务类型：`rm_panel_control/srv/ExecuteControl`
- 计划话题：`/panel_control/command_plan`
- 服务节点：`/panel_control`

launch 只启动服务节点：

```bash
ros2 launch rm_panel_control panel_control.launch.py
```

调用示例：

```bash
ros2 service call /execute_control rm_panel_control/srv/ExecuteControl \
"{control_name: 'toggle4', current_state: 'up', target_state: 'down', execute: true, confirm: 'EXECUTE'}"
```

支持 `toggle1`–`toggle8`、`launch_bar`、`LDG`、`FLAP`、`landing_gear`、`jett_bottom` 和 `emerge_park`。完整调用方式、状态机和夹爪逻辑见工作空间根目录的 `README.md`。
