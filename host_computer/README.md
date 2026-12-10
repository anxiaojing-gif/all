# 双 RX75 上位机

上位机支持左右两台 RX75 的状态监视。默认使用内置模拟器，另提供 ROS 2 离线联调和实机只读模式。

## Ubuntu 上启动

已有 `.venv` 时，可以从任意 Ubuntu 目录直接启动桌面版。启动脚本会使用项目的虚拟环境，并将工作目录切换到 `host_computer`。

```bash
~/projects/rx75-manager/host_computer/launch-rx75
```

将启动脚本注册到 `PATH` 后，可从任意终端运行。默认信号由内置模拟器生成。传入 `--mode ros2` 时，脚本加载相邻 `qudong` 的 ROS 环境，默认使用 `config/rx75_ros.json`。独立部署时可用 `RX75_ROS_ENV` 指定 `qudong/ros-env.bash` 的路径。`--config` 可指定其他订阅配置。

| 运行方式 | 配置示例 | 数据链路 |
| --- | --- | --- |
| 内置模拟 | [simulator.json](config/simulator.json) | 内置模拟样本 → 界面或终端 |
| ROS 2 离线联调 | [rx75_offline.json](config/rx75_offline.json) | 模拟发布器 `/left_arm`、`/right_arm` → 上位机 → `/rx75_host/left`、`/rx75_host/right` |
| ROS 2 实机只读 | [rx75_ros.json](config/rx75_ros.json) | 现场驱动 `/left`、`/right` → 上位机 → `/rx75_host/left`、`/rx75_host/right` |

在 Ubuntu 22.04、系统 Python 3.10 下，从项目根目录进入 `host_computer`。终端模式仅需 Python 标准库。

```bash
cd host_computer
python3 -m rx75_host --headless --duration 2
python3 -m rx75_host --headless --scenario left_offline --duration 2 --export logs/left-offline.csv
```

桌面模式使用 PySide6。具备 `python3-venv` 和可访问的 Python 软件源时，在同一目录执行以下命令。

```bash
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
python -m pip install -e '.[gui]'
python -m rx75_host
```

如果英文和数字可以显示，但中文全变成方框，请在 Ubuntu 中安装中文字体后关闭并重开上位机。这一步也适用于在 WSL 中运行的 Ubuntu。

```bash
sudo apt install fonts-noto-cjk
fc-cache -f
fc-list :lang=zh family | head
```

如果软件源的构建工具导致可编辑安装报 `build_editable` 错误，可以只安装图形依赖，并从 `host_computer` 目录直接运行源码。

```bash
python -m pip install 'PySide6-Essentials==6.8.3'
python -m rx75_host
```

桌面模式的场景选择器支持左右臂断联、左臂关节故障、右臂六维力超时和左臂接近限位。切回正常可观察告警清除和重新自检。默认事件日志为 `logs/events.jsonl`。可以用 `--log` 指定其他路径。CSV 导出包含本次会话最近 1000 条事件，连续追溯可查看 JSONL。终端和桌面都可使用 `--config` 加载 JSON 配置，示例在 `config/`。

## 桌面工作区

| 页面 | 操作 |
| --- | --- |
| 系统总览 | 查看双臂反馈、自检和当前告警。点击最近告警的项目码可进入对应设备的故障记录。 |
| 关节与六维力 | 在双臂、左臂和右臂间切换，逐轴读电压、电流、温度和原始故障码。六维力曲线可选择 5、10 或 30 秒时间窗，暂停曲线时关节读数继续更新。 |
| 末端与通信 | 查看夹爪开度、编码器及灵巧手六个通道的状态和故障码。内置模拟模式支持指定夹爪目标开度和灵巧手姿态。 |
| 自检与故障 | 按设备、事件类型、项目码或原始码筛选，查看告警排查提示。CSV 菜单可导出当前筛选结果或本次会话全部事件。 |
| 工程维护 | 对照驱动输入和上位机输出话题、数据年龄及近期接收率，校验 JSON，保存当前配置副本或导出联调快照。快照包含设备反馈、事件、接收率和上位机接收至绘制时延。 |

在桌面中可用 `Alt+1` 到 `Alt+5` 切换页面。应用顶部显示当前数据模式，底部显示双臂通信状态。

## 无真机时的 ROS 2 联调

离线联调在同一个 Ubuntu 或 WSL 发行版里运行两个进程。模拟发布器提供 RX75 驱动格式的状态消息，上位机订阅后转换、显示，并发布标准话题。

### 1. 安装并构建

在 Ubuntu 22.04 的系统终端执行。第一次安装时，按官方指南设置 UTF-8 locale、Ubuntu Universe 和 ROS 2 软件源，然后安装基础包与构建工具。本项目的桌面界面继续使用已有的 PySide6 虚拟环境。 [ROS 2 Humble 安装指南](https://docs.ros.org/en/humble/Installation/Ubuntu-Install-Debs.html) · [官方软件源设置步骤](https://github.com/ros2/ros2_documentation/blob/humble/source/Installation/_Apt-Repositories.rst)

```bash
sudo apt update
sudo apt install ros-humble-ros-base ros-dev-tools ros-humble-rosidl-default-generators
```

先按 [qudong 工作区说明](../qudong/README.md) 构建驱动和消息包，再加载 ROS 环境检查消息类型。

```bash
cd ~/projects/rx75-manager/host_computer
source ../qudong/ros-env.bash
ros2 interface show rm_ros_interfaces/msg/Sixforce
```

应看到 `Sixforce` 的六个字段。以下两终端使用域 `75` 和 `qudong` 提供的本机 Fast DDS 共享内存配置。现场驱动使用域 `76`。

### 2. 终端 A 发布模拟话题

```bash
cd ~/projects/rx75-manager/host_computer
export ROS_DOMAIN_ID=75
source ../qudong/ros-env.bash
python3 -m rx75_host.ros2_simulator
```

看到「正在发布 ROS 2 模拟状态」后，保持此终端运行。

### 3. 终端 B 查看话题并启动上位机

```bash
cd ~/projects/rx75-manager/host_computer
export ROS_DOMAIN_ID=75
source ../qudong/ros-env.bash
ros2 topic echo /left_arm/joint_states --no-daemon --once
./launch-rx75 --mode ros2 --config config/rx75_offline.json
```

第一条话题读取命令应返回左臂的七个关节名和位置。窗口顶部会显示「离线联调 · ROS 2 模拟话题」。在「关节与六维力」页检查左右臂的七轴角度及力曲线，在总览确认两臂都收到话题。无桌面时，可用 `python3 -m rx75_host --mode ros2 --config config/rx75_offline.json --headless --duration 3` 查看接收状态。上位机运行期间，可在同一 ROS 域用 `ros2 topic echo /rx75_host/left/joint_states --no-daemon --once` 检查转换后的输出。

在终端 A 按 `Ctrl+C` 后，用 `python3 -m rx75_host.ros2_simulator --scenario left_offline` 重启发布器。待右臂恢复更新后，确认左臂仍报告反馈超时 `ARM-001`。换用 `--scenario right_force_loss` 可以检查右臂六维力超时 `FT-001`，或用 `--scenario left_joint_fault` 检查左臂 J2 的模拟原始故障码 `0xF001`。恢复默认启动后，在「自检与故障」页观察故障清除记录。

这一轮确认厂家消息类型能构建、模拟话题能发布、上位机能订阅和显示，以及超时能正确定位。现场首次联调再核对实际关节顺序与单位、设备 UDP 数据、末端通信和采集至显示时延。

## 接入 ROS 2 与厂家驱动

驱动包、厂家 SDK 和消息定义由 [qudong](../qudong/README.md) 提供。双臂的控制器 IP、UDP 接收地址和端口由 `qudong/src/rm_driver/config/` 中的左右臂 YAML 管理。使用修改后的现场参数前，先安装更新后的驱动配置。

在 Ubuntu 终端 A 启动双臂及末端驱动。以下命令在前台运行，按 `Ctrl+C` 停止。需要在同一个 Bash 终端查询话题时，可改用 `source run-arms.sh`，随后用 `fg` 和 `Ctrl+C` 停止后台驱动。

```bash
cd ~/projects/rx75-manager/qudong
bash run-arms.sh
```

在 Ubuntu 终端 B 启动上位机。通过「关节与六维力」查看左右臂，通过「末端与通信」查看夹爪和灵巧手。

```bash
cd ~/projects/rx75-manager/host_computer
./launch-rx75 --mode ros2
```

### 输入映射配置

换机械臂时，编辑或复制 [rx75_ros.json](config/rx75_ros.json)，在 `arms.left` 和 `arms.right` 下分别填写驱动命名空间、话题名、消息类型、字段路径、关节顺序和换算系数。两侧可配置不同轴数，输出话题名固定。随工程提供的 RX75 配置使用 `/left` 和 `/right`，两侧的关节名均为 `joint1` 到 `joint7`。话题名、消息类型与字段的默认定义集中在 [rx75_topic_mapping.json](rx75_host/rx75_topic_mapping.json)。未覆盖的数据流使用这个文件里的定义。

从项目根目录执行以下命令，创建现场配置副本。

```bash
cd host_computer
cp -n config/rx75_ros.json config/robot_site.json
```

先从驱动采样，确认输入话题的类型、字段和实际单位。下列命令使用 RX75 左臂关节话题作示范。换臂时将命令里的话题和消息类型替换为实际值。[驱动启动与环境](../qudong/README.md#与-rx75-上位机联调)

```bash
source ../qudong/ros-env.bash
ros2 topic info /left/joint_states --no-daemon --verbose
ros2 interface show sensor_msgs/msg/JointState
timeout 8s ros2 topic echo /left/joint_states --no-daemon --once --qos-reliability best_effort
```

| 配置项 | 填法 |
| --- | --- |
| `arms.<left 或 right>.namespace` | 驱动命名空间。相对话题名会拼接此命名空间，`/` 开头的话题名直接使用。 |
| `arms.<侧>.joint_names` | 按上位机所需顺序填写关节名。列表长度决定此侧的轴数，输出的 `JointState.name` 采用该列表。配置 `fields.names` 时，输入消息的关节名集合须与这个列表匹配。 |
| `arms.<侧>.topics.<数据流>` | 仅改话题名可填字符串，例如 `"joints": "/robot/joint_states"`。对象可指定 `topic`、`type`（`包名/msg/消息名`）和 `fields`。当 `fields` 出现在配置中时，它会替换该数据流的整组默认字段。更换消息类型时须提供 `fields`，并在启动上位机的终端加载定义该消息的 ROS 工作区。 |
| `fields.values` | 数组字段路径，或按顺序列出的单值字段路径，例如 `wrench.force.x`。`fields.names` 可读取关节名数组并按 `joint_names` 重排。`fields.count` 可校验数组长度，`fields.stamp` 可读取 `builtin_interfaces/msg/Time` 时间戳。 |
| `order`、`scale` | 无关节名的逐轴输入可用 `order` 重排，索引从 0 开始。`[1, 0]` 表示先取输入第 2 项，再取第 1 项。`order` 与 `fields.names` 二选一。`scale` 对该数据流的每个物理量乘以同一个系数，默认为 `1`。 |
| 可选反馈 | 将该型号没有的电气量或故障反馈设为 `null`。有六维力反馈时将 `force_enabled` 设为 `true`，将实际参考系写入 `force_frame`，并按 `Fx, Fy, Fz, Mx, My, Mz` 提取分量。输出的 `header.frame_id` 使用这个参考系名称。需要限位判断时按关节顺序填写 `limits_rad`，每轴一组弧度上下限。 |
| `tools.<设备>.topics.<数据流>` | `ros2_topics` 后端的 `left_gripper` 提供 `position` 和 `health`，`right_hand` 提供 `status`。可覆盖话题名、消息类型及字段路径。换臂后如果原末端设备未接入，将对应设备的 `enabled` 设为 `false`。 |

例如左臂在 `/new_arm/feedback/angles_deg` 用 `Float64MultiArray` 按 `elbow`、`base` 顺序发布角度（°）。将配置副本中 `arms.left` 的对象替换为以下内容，并按现场设备填写 `arms.right` 和 `tools`。

```json
{
  "namespace": "/new_arm",
  "joint_names": ["base", "elbow"],
  "force_enabled": false,
  "topics": {
    "joints": {
      "topic": "feedback/angles_deg",
      "type": "std_msgs/msg/Float64MultiArray",
      "fields": {"values": "data"},
      "order": [1, 0],
      "scale": 0.017453292519943295
    },
    "joint_errors": null,
    "arm_errors": null,
    "electrical_voltage": null,
    "electrical_current": null,
    "electrical_temperature": null
  }
}
```

### 加载并核对换臂配置

1. 在「工程维护」选择「按 ROS 2 模式校验」，用「校验 JSON」检查 `config/robot_site.json`。校验通过后，以指定文件重启上位机。启动时会加载配置中的消息类型，并检查字段路径是否存在。

   ```bash
   ./launch-rx75 --mode ros2 --config config/robot_site.json
   ```

2. 在「工程维护」核对该侧的「输入来源」和「上位机话题」。有效的通道应持续更新数据年龄和接收率。缺少并设为 `null` 的通道显示「未配置」。
3. 在另一个终端进入 `host_computer`，加载同一 ROS 环境和域，读取上位机输出。

   ```bash
   source ../qudong/ros-env.bash
   timeout 8s ros2 topic echo /rx75_host/left/joint_states --no-daemon --once
   ```

   以上例为例，输入 `data: [180.0, 90.0]` 对应输出 `name: [base, elbow]` 和 `position` 约 `[1.5708, 3.1416]` rad。界面按相同顺序显示 `90°`、`180°`。

输入持续有消息而标准话题取不到样本时，先检查启动终端的消息类型、字段、长度或数值校验提示，再核对 `joint_names` 或 `order`、`scale` 和两终端的 ROS 域。回到 RX75 现场配置时，用 `--config config/rx75_ros.json` 重启。 [现场测试与留证](<../文档撰写/双 RX75 上位机测试方案与操作说明.md>)

### 上位机标准话题

在 ROS 2 模式下，上位机将通过校验的状态样本用于界面显示，并发布下表中的只读反馈。`{side}` 为 `left` 或 `right`，数组顺序以 `joint_names` 为准。已配置的源时间戳随关节和六维力消息转发，缺少源时间戳时为零。

| 话题 | ROS 2 消息类型 | 数据 |
| --- | --- | --- |
| `/rx75_host/{side}/joint_states` | `sensor_msgs/msg/JointState` | 关节名和角度（rad） |
| `/rx75_host/{side}/wrench` | `geometry_msgs/msg/WrenchStamped` | 力（N）、力矩（N·m）和参考系 |
| `/rx75_host/{side}/joint_error_codes`、`/rx75_host/{side}/arm_error_codes` | `std_msgs/msg/Int64MultiArray` | 各轴故障码、整臂故障码列表 |
| `/rx75_host/{side}/joint_voltage`、`/rx75_host/{side}/joint_current`、`/rx75_host/{side}/joint_temperature` | `std_msgs/msg/Float64MultiArray` | 各轴电压（V）、电流（mA）、温度（°C） |
| `/rx75_host/left/gripper/opening_percent`、`/rx75_host/left/gripper/state` | `std_msgs/msg/Float64`、`std_msgs/msg/Int64` | 夹爪开度（0–100）和夹持状态码 |
| `/rx75_host/right/hand/angles_raw`、`/rx75_host/right/hand/positions_raw`、`/rx75_host/right/hand/axis_states`、`/rx75_host/right/hand/force_mn` | `std_msgs/msg/Int64MultiArray` | 灵巧手六通道角度原始值、位置原始值、状态码和力（mN） |
| `/rx75_host/right/hand/error_code` | `std_msgs/msg/Int64` | 整手错误码 |

标准话题按已启用的数据流发布。末端标准话题对应 `ros2_topics` 后端，`hand/force_mn` 还需要启用右手 `force_enabled`。驱动输入使用 `/rx75_host` 之外的命名空间以防止消息回流。下游 ROS 节点可订阅这些固定话题，并按 `JointState.name` 识别当前机型的关节。

现有驱动可以持续发布缓存。ROS 模式显示话题是否仍有数据，并将设备采样自检标为待验证。整臂故障码同数量换码仍需验证厂家缓存行为。上位机的绘制计时使用本机单调时钟，统计接收至绘制耗时。设备采样至显示的合同指标需要真实设备采样时间或经确认的测量方案。

## 验证

```bash
python3 -m unittest discover -s tests -v
```

修改话题映射时可单独运行 `python3 -m unittest discover -s tests -p test_ros_adapter.py -v`。该组测试覆盖自定义话题、字段、单位换算、轴序、错误消息和末端反馈。[代码入口与模块索引](<../文档撰写/双 RX75 上位机代码目录说明.md>)

## 夹爪与灵巧手

默认模拟模式会在「末端与通信」显示左侧 DM-TacG-W2M 夹爪和右侧 RH56F1 灵巧手。选择「左夹爪掉线」或「右灵巧手掉线」，可在「自检与故障」跟踪对应设备的 `TOOL-001`。模拟开合和指定姿态按钮等待连续三个新反馈样本到位后报告完成。事件导出含 `device_id` 和 `source`，绘制统计中的末端样本对应页面实际显示的位置反馈。

```bash
python -m rx75_host --headless --scenario right_hand_offline --duration 2 --export logs/tool-offline.csv
```

`config/rx75_ros.json` 通过 `ros2_topics` 接收 `qudong` 的末端反馈。

| 设备 | 驱动输入话题 | 显示内容 |
| --- | --- | --- |
| 左夹爪 | `/left/dm_gripper/position`、`/left/dm_gripper/state` | AG95 协议的位置原始值、开度百分比和夹持状态 |
| 右灵巧手 | `/right/rm_driver/udp_hand_status` | 六通道角度和位置原始值、受力（mN）、状态码和整手错误标志 |

右臂 YAML 中的 `udp_hand: true` 随驱动启动下发。需确认右控制器识别到灵巧手并产生有效状态。若界面持续等待或数值始终为零，可在加载 `qudong/ros-env.bash` 后检查上述话题，例如 `ros2 topic echo --once /right/rm_driver/udp_hand_status`。界面的数据年龄按收到 ROS 话题的时间计算。右臂驱动可重发缓存，需在现场核验有效采样。

使用提供 `rm_ros_interfaces/srv/ReadToolRegisters` 的兼容外部驱动时，可通过自定义配置启用既有 `rx75_modbus_rtu` 后端。查询会核对端口模式与波特率，并读取保持寄存器或输入寄存器。 [睿尔曼 Modbus 指令集](https://develop.realman-robotics.com/robot4th/json/modbusfour/)

- 在自定义配置中为每台末端核对 `rs485_port`、`address` 和 `baudrate`。法兰工具口填 `"tool"`，控制器侧接口填 `"controller"`。服务地址按该侧配置的 ROS 命名空间生成。
- **右灵巧手 RH56F1** 已按手册读取实际角度、每轴故障和状态。配置中的地址 `1` 和波特率 `115200` 来自手册默认值，现场可能已经变更。确认读力后可启用 `force_enabled`。
- **左夹爪** 根据具体型号、固件和手册填写 `registers`。至少填写 `opening_percent` 或 `encoder`，可补充 `fault_code`、`temperature_c`、`current_raw`。各项的 `address` 填协议中的实际地址，`type` 可为 `holding` 或 `input`，`words` 支持 1 或 2，`signed` 指定有符号值，`word_order` 可为 `high_first` 或 `low_first`。`opening_percent` 和 `temperature_c` 可设 `scale`。采用编码器读数时，可用实测的 `calibration.open_encoder` 与 `calibration.travel_counts` 换算开度。缺少故障寄存器时，自检显示待核验。
- **故障代码** `TOOL-001` 表示通信或设备反馈超时，`TOOL-002` 表示厂家设备故障，`TOOL-003` 表示部分反馈过期。故障恢复以新收到的有效反馈为准。

实机末端提供只读监控，动作自检按钮用于模拟。原先的 `daimon_grpc`、`inspire_serial` 和 `modbus_rtu` 仍可通过旧配置显式使用。
