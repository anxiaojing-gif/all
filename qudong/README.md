# 618 机械臂面板控制工作空间

本工作空间用于控制左臂面板上的拨杆、起落架、按钮和旋钮。项目已经拆成三个 ROS 2 Humble 软件包：

| 包名 | 作用 |
| --- | --- |
| `rm_driver` | 睿尔曼 RX75 机械臂驱动，以及左侧 DM 夹爪的开度、力度、速度、初始化和反馈接口。 |
| `rm_panel_control` | 面板控件状态机、C++ 服务、执行计划消息、预设姿态、CLI 和 launch。 |
| `rm_ros_interfaces` | 睿尔曼消息定义，跟随本工作空间一起编译，避免依赖其他工作空间。 |

`rm_panel_control` 只负责生成和执行高层计划，通过 ROS 话题与服务控制已经运行的 `rm_driver`。它不会自行创建第二套机械臂或夹爪连接。

## 与 RX75 上位机联调

从当前工作区构建时，可使用独立目录 `build/site`、`install/site`，适用于从其他电脑复制过来的旧构建缓存。

```bash
cd ~/projects/rx75-manager/qudong
source /opt/ros/humble/setup.bash
MAKEFLAGS=-j2 colcon --log-base log/site build --base-paths src \
  --build-base build/site --install-base install/site --executor sequential \
  --cmake-args -DBUILD_TESTING=OFF -DPython3_EXECUTABLE=/usr/bin/python3
```

在 Bash 中执行 `source ~/projects/rx75-manager/qudong/run-arms.sh`，即可加载 ROS 2 环境并在后台启动驱动。驱动运行期间可在同一个终端直接执行 `ros2 topic list` 等命令。停止驱动时，执行 `fg` 将它切到前台，再按 `Ctrl+C`。也可用 `bash run-arms.sh` 在前台启动驱动。

启动脚本调用 `src/rm_driver/launch/rm_driver.launch.py`，从已安装的 YAML 加载参数，启动两台机械臂、左夹爪节点和右灵巧手控制服务。`dm_gripper_config.yaml` 中的 `auto_init` 决定左夹爪是否在启动时尝试初始化。修改现场 YAML 后重新执行上面的构建命令，安装更新后的配置。

在另一个终端运行 `~/projects/rx75-manager/host_computer/launch-rx75 --mode ros2`。驱动和上位机通过 `ros-env.bash` 加载相同的消息包、ROS 域和 Fast DDS 配置。该脚本优先加载 `install/site`，常规 `build.sh` 的产物可从 `install` 加载。

### 核对驱动反馈与上位机输出

在已加载环境、且驱动与上位机都在运行的终端检查以下话题，每条命令取一条反馈。

```bash
timeout 8s ros2 topic echo /left/joint_states --no-daemon --once
timeout 8s ros2 topic echo /rx75_host/left/joint_states --no-daemon --once
timeout 8s ros2 topic echo /left/dm_gripper/position --no-daemon --once
timeout 8s ros2 topic echo /rx75_host/left/gripper/opening_percent --no-daemon --once
```

`/left`、`/right` 下的驱动话题供现场接口检查。`/rx75_host/left`、`/rx75_host/right` 下的话题由运行中的上位机发布，可供下游程序读取。设备 IP、UDP 端口和夹爪初始化仍通过本工作区的 YAML 配置。接入其他机械臂时，在上位机 JSON 按侧指定输入类型、字段、关节顺序和换算系数。 [上位机输入配置](../host_computer/README.md#输入映射配置) · [上位机标准话题](../host_computer/README.md#上位机标准话题)

## 一、目录

```text
qudong/
├── build.sh
├── run.sh
├── run-arms.sh
├── ros-env.bash
├── src/
│   ├── rm_driver/
│   ├── rm_panel_control/
│   └── rm_ros_interfaces/
└── README.md
```

主要文件：

- `src/rm_panel_control/config/control_workflows.yaml`：所有控件、姿态、夹爪开度和状态转移配置。
- `src/rm_panel_control/src/control_plan.cpp`：把控件请求转换成逐步执行计划。
- `src/rm_panel_control/src/panel_control.cpp`：提供 `/execute_control` 服务并执行计划。
- `src/rm_panel_control/src/panel_control_cli.cpp`：可选的 C++ 命令行客户端。
- `src/rm_panel_control/launch/panel_control.launch.py`：**只启动面板控制节点**。

## 二、编译

环境要求：Ubuntu 22.04、ROS 2 Humble、`colcon`、`yaml-cpp`。

```bash
cd ~/projects/rx75-manager/qudong
bash build.sh
```

手动编译：

```bash
source /opt/ros/humble/setup.bash
cd ~/projects/rx75-manager/qudong
colcon build --cmake-args \
  -DBUILD_TESTING=ON \
  -DPython3_EXECUTABLE=/usr/bin/python3 \
  -DPYTHON_EXECUTABLE=/usr/bin/python3
source ros-env.bash
```

## 三、启动顺序

### 1. 外部启动驱动和夹爪

面板 launch 不启动 `rm_driver`。必须先在另一个终端启动真实驱动和左侧 DM 夹爪服务。例如：

```bash
cd ~/projects/rx75-manager/qudong
bash run-arms.sh
```

如果现场已经由其他终端启动了正确的驱动，不要重复启动。面板控制至少需要以下接口：

```text
/left/rm_driver/movej_cmd
/left/rm_driver/movej_result
/left/rm_driver/move_stop_cmd
/left/rm_driver/move_stop_result
/left/dm_gripper/set_position
/left/dm_gripper/set_force
/left/dm_gripper/set_velocity
/left/dm_gripper/position
```

### 2. 只启动面板控制节点

```bash
cd ~/projects/rx75-manager/qudong
source ros-env.bash
ros2 launch rm_panel_control panel_control.launch.py
```

使用 `build.sh` 在默认 `install/` 构建时，也可在已设置相同 `ROS_DOMAIN_ID` 和 DDS 环境的终端执行：

```bash
bash run.sh
```

该 launch 只启动 `/panel_control` 节点，不会启动 `rm_driver_node` 或 `dm_gripper_control_service`。

ROS 2 服务必须由某个节点提供；这里由唯一的 `/panel_control` 节点提供，服务地址是根级 `/execute_control`，不再是 `/left/panel_control/execute` 这种带节点层级的形式。

## 四、直接调用服务

服务信息：

```text
服务名: /execute_control
服务类型: rm_panel_control/srv/ExecuteControl
```

请求字段：

```text
string control_name
string current_state
string target_state
bool execute
string confirm
```

响应字段：

```text
bool success
string message
ControlCommand plan
int32 final_gripper_position
```

`execute: false` 只生成计划，不发送机械臂或夹爪指令。实际执行必须同时提供：

```text
execute: true
confirm: 'EXECUTE'
```

### 1. 拨杆切换

先在 `up` 后切到 `down` 的流程：

```bash
ros2 service call /execute_control rm_panel_control/srv/ExecuteControl \
"{control_name: 'toggle4', current_state: 'up', target_state: 'down', execute: true, confirm: 'EXECUTE'}"
```

只预览：

```bash
ros2 service call /execute_control rm_panel_control/srv/ExecuteControl \
"{control_name: 'toggle4', current_state: 'up', target_state: 'down', execute: false, confirm: ''}"
```

`current_state` 必须与现场实际状态一致。`current_state` 和 `target_state` 只能使用 `up`、`down`，且不能相同。

### 2. 起落架

```bash
ros2 service call /execute_control rm_panel_control/srv/ExecuteControl \
"{control_name: 'landing_gear', current_state: 'down', target_state: 'up', execute: true, confirm: 'EXECUTE'}"
```

起落架会自动使用 settle 和 lift 两段路径；夹紧目标为 `120`，允许范围 `120–145`，接触停止可接受。

### 3. `jett_bottom` 按钮

按钮一次调用完成完整循环，不需要单独的 press 和 exit 命令：

```bash
ros2 service call /execute_control rm_panel_control/srv/ExecuteControl \
"{control_name: 'jett_bottom', current_state: 'preop', target_state: 'pressed', execute: true, confirm: 'EXECUTE'}"
```

状态转移：

```text
left_panel_2_pre_op
→ jett_bottom_mid
→ jett_bottom_on
→ jett_bottom_mid
→ left_panel_2_pre_op
```

按下过程中夹爪保持 `0`；回到预操作位后自动开到 `200`。两个中间段使用连接轨迹，不在 `jett_bottom_mid` 单独停顿。

### 4. `emerge_park` 旋钮

旋钮状态包括预操作位、`0` 档、`90` 档、`0/90` 之间的过渡位，以及 `90` 档专用退让位。

从预操作位进入 0 档：

```bash
ros2 service call /execute_control rm_panel_control/srv/ExecuteControl \
"{control_name: 'emerge_park', current_state: 'preop', target_state: '0', execute: true, confirm: 'EXECUTE'}"
```

从预操作位进入 90 档：

```bash
ros2 service call /execute_control rm_panel_control/srv/ExecuteControl \
"{control_name: 'emerge_park', current_state: 'preop', target_state: '90', execute: true, confirm: 'EXECUTE'}"
```

进入 90 档时路径为：

```text
emerge_park_pre_op
→ emerge_park_90_exit
→ emerge_park_90
```

从 0 档旋转到 90 档：

```bash
ros2 service call /execute_control rm_panel_control/srv/ExecuteControl \
"{control_name: 'emerge_park', current_state: '0', target_state: '90', execute: true, confirm: 'EXECUTE'}"
```

从 90 档旋转到 0 档：

```bash
ros2 service call /execute_control rm_panel_control/srv/ExecuteControl \
"{control_name: 'emerge_park', current_state: '90', target_state: '0', execute: true, confirm: 'EXECUTE'}"
```

两个方向都无停顿经过 `emerge_park_mid`。旋转完成后：

- 目标为 0 档：夹爪开到 `200`，直接返回 `emerge_park_pre_op`。
- 目标为 90 档：夹爪开到 `200`，连接经过 `emerge_park_90_exit`，以 `20%` 速度返回 `emerge_park_pre_op`。

从 0 档退出：

```bash
ros2 service call /execute_control rm_panel_control/srv/ExecuteControl \
"{control_name: 'emerge_park', current_state: '0', target_state: 'preop', execute: true, confirm: 'EXECUTE'}"
```

从 90 档退出：

```bash
ros2 service call /execute_control rm_panel_control/srv/ExecuteControl \
"{control_name: 'emerge_park', current_state: '90', target_state: 'preop', execute: true, confirm: 'EXECUTE'}"
```

90 档退出前会先把夹爪开到 `200`，再经过 `emerge_park_90_exit` 返回预操作位。

## 五、C++ CLI

也能使用随包安装的 C++ CLI：

```bash
ros2 run rm_panel_control panel_control_cli toggle4 up down
ros2 run rm_panel_control panel_control_cli toggle4 up down --execute --confirm EXECUTE

ros2 run rm_panel_control panel_control_cli jett_bottom preop pressed
ros2 run rm_panel_control panel_control_cli emerge_park 0 90
ros2 run rm_panel_control panel_control_cli emerge_park 90 preop
```

不加 `--execute` 时只预览计划。

## 六、控件一览

| 控件 | 类型 | 预操作位 | 状态/路径 | 夹爪 |
| --- | --- | --- | --- | --- |
| `toggle1`–`toggle3` | 拨杆 | `toggle_123_pre_op` | up/down | 150 → 30 → 150 |
| `toggle4`、`toggle6` | 拨杆 | `toggle_456_pre_op` | up/down | 150 → 30 → 150 |
| `toggle5` | 拨杆 | `toggle_456_pre_op` | up/down | 150 → 45 → 150 |
| `toggle7` | 拨杆 | `toggle_7_pre_op` | up/down | 150 → 30 → 150 |
| `toggle8` | 拨杆 | `toggle_89_pre_op` | up/down | 150 → 30 → 150 |
| `launch_bar` | 拨杆 | `left_panel_pre_op` | up/down | 150 → 40–60 → 150 |
| `LDG` | 拨杆 | `left_panel_pre_op` | up/down | 150 → 30–60 → 150 |
| `FLAP` | 三段拨杆 | `left_panel_pre_op` | up/mid/down | 150 → 20–35 → 150 |
| `jett_bottom` | 按钮 | `left_panel_2_pre_op` | preop/mid/pressed/mid/preop | 0 → 200 |
| `emerge_park` | 旋钮 | `emerge_park_pre_op` | 0/mid/90，90 有专用退让位 | 100，接受 100–130 → 200 |
| `landing_gear` | 两段式起落架 | `landing_gear_pre_op` | settle/lift | 200 ↔ 120（120–145） |

## 七、配置文件

直接编辑：

```text
src/rm_panel_control/config/control_workflows.yaml
```

文件中的姿态、控件类型、预操作位、档位、夹爪目标和速度都带有中文注释。修改后重新执行对应安装目录的构建命令，再在新 Bash 终端重启面板节点。

```bash
source ros-env.bash
ros2 launch rm_panel_control panel_control.launch.py
```

硬件 IP、左右臂配置和夹爪初始化参数仍在：

```text
src/rm_driver/config/rm_rx75_left_config.yaml
src/rm_driver/config/rm_rx75_right_config.yaml
src/rm_driver/config/dm_gripper_config.yaml
```

## 八、计划数据

服务发布：

```text
/panel_control/command_plan
rm_panel_control/msg/ControlCommand
```

每个 `ControlStep` 包含：

- 动作类型：`MOVE_ARM`、`OPEN_GRIPPER`、`HOLD_GRIPPER`。
- 步骤名和姿态名。
- 七轴关节角，单位弧度。
- 夹爪目标值和允许范围。
- 是否允许接触停止。
- 本步速度百分比。
- 是否通过 `trajectory_connect` 连接下一条轨迹。

## 九、测试

以下命令使用 `bash build.sh` 生成的默认 `build/` 和 `install/`，其中已开启测试。

```bash
source /opt/ros/humble/setup.bash
source install/setup.bash
colcon test --packages-select rm_panel_control rm_driver \
  --ctest-args -R 'control_plan_test|launch_config|dm_gripper_protocol'
colcon test-result --verbose
```

## 十、故障排查

### 服务不存在

```bash
ros2 service list | grep execute_control
ros2 node list --no-daemon
```

应看到 `/panel_control` 和 `/execute_control`。

### 找不到机械臂或夹爪

```bash
ros2 topic list | grep /left/rm_driver
ros2 topic list | grep /left/dm_gripper
```

面板 launch 不负责启动驱动。请先在外部终端启动正确的 `rm_driver` 实例。

### 出现两个 `/left/rm_driver`

停止旧实例，或在两个终端设置相同的独立 ROS 域：

```bash
export ROS_DOMAIN_ID=42
```

检查：

```bash
ros2 topic info /left/rm_driver/movej_result
```

必须只有一个发布者。

## 十一、迁移到其他电脑

复制完整工作空间，或传输不含 `build/`、`install/`、`log/` 的便携压缩包。新电脑安装 ROS 2 Humble 后运行：

```bash
bash build.sh
source ros-env.bash
```

运行前必须根据现场网络修改驱动 YAML 中的 IP、UDP 端口和夹爪设备参数。
