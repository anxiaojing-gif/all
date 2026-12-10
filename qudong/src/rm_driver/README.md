# rm_driver

PA2 双臂 RX75 驱动、右手 `control_hand` 服务和左侧 DM AG95 夹爪 `control_dm_gripper` 服务。

## 内容与来源

- 机械臂：复制新版 RealMan `rm_driver` 的源码、SDK 头文件及 v1.1.5 动态库，使用左臂 `RXL75`、右臂 `RXR75`，各 7 自由度。
- hand：移植旧版 `hand_control_service.cpp`、`hand_tool.cpp` 和 `HandControl.srv`。保留每次请求启动独立子进程的方式，以及原来的 Modbus 配置、寄存器值和动作顺序。
- DM 夹爪：整合 `rm_dm_gripper` 的初始化、停止、位置/力度/速度设置和 5 Hz 状态发布。使用独立节点持续连接左臂，统一开合接口复用 `HandControl.srv`。
- 消息：配套 `rm_ros_interfaces` 已复制到同一工作空间的 `src/rm_ros_interfaces`，保留消息类型名称以兼容现有业务节点。
- SDK 按 x86_64 / aarch64 自动选择，随包安装到 `lib/rm_driver/sdk`，可执行文件通过相对 RPATH 加载。无需安装 SDK 到 `/usr/local`，也无需 source 任何旧驱动工作空间。
- 已补充 `RXL75` / `RXR75` 型号识别。节点名和 `rm_driver/...` 话题前缀保留原协议名称，并非依赖旧 `rm_driver` 包。

## 网络与关节配置

编辑本包的左右臂 YAML，并根据实际设备地址和本机网卡填写网络参数。从包启动时读取安装目录中的 YAML，修改后重新构建以安装更新后的配置。 [左臂 YAML](config/rm_rx75_left_config.yaml) · [右臂 YAML](config/rm_rx75_right_config.yaml)

| 参数 | 左臂 | 右臂 |
| --- | --- | --- |
| `arm_type` | `RXL75` | `RXR75` |
| `arm_ip` | 左臂控制器地址 | 右臂控制器地址 |
| `tcp_port` | `8080` | `8080` |
| `udp_ip`（本机接收地址） | 控制器可达的本机地址 | 控制器可达的本机地址 |
| `udp_port` | `8091` | `8092` |
| `udp_cycle` | `5` ms | `5` ms |

IP 必须与实际设备及本机网卡一致。hand 的 IP / TCP 端口由启动文件读取右臂配置并传入，替代旧工具中写死的 `21.125.253.118:8080`，修改右臂地址后不需要再次修改 C++ 源码。

沿用旧系统 `/left`、`/right` 命名空间及 `joint1` 至 `joint7` 的关节名，兼容 `rm_path_planning` 中的关节状态聚合逻辑。

## 构建与启动

在新终端从 `qudong` 工作区构建并启动驱动。使用 `install/site` 的现场构建方式见工作区说明。 [工作区构建说明](../../README.md#与-rx75-上位机联调)

```bash
cd ~/projects/rx75-manager/qudong
bash build.sh
bash run-arms.sh
```

加载 `ros-env.bash` 后，也可使用 `ros2 launch rm_driver rm_rx75_driver.launch.py` 启动相同节点。

启动后提供：

- `/left/rm_driver`、`/right/rm_driver`：机械臂控制节点。
- `/left/joint_states`、`/right/joint_states`：关节状态。
- `/left/rm_driver/...`、`/right/rm_driver/...`：原有控制话题。
- `/right/control_hand`：右手服务，类型为 `rm_driver/srv/HandControl`。
- `/left/control_dm_gripper`：左夹爪服务，同样使用 `rm_driver/srv/HandControl`。
- `/left/dm_gripper/...`：左夹爪的数值设置服务和状态话题。

上位机默认读取两侧关节、电气、故障和已启用的六维力反馈。它还从 `/left/dm_gripper/position`、`/left/dm_gripper/state` 和 `/right/rm_driver/udp_hand_status` 读取末端状态。右手反馈需要右臂 YAML 中的 `udp_hand: true` 及控制器有效上报。换臂时可从这些原始话题取样，确认消息类型、字段和单位，再编辑上位机的输入映射。 [现场配置](../../../host_computer/config/rx75_ros.json) · [适配及核对方法](../../../host_computer/README.md#输入映射配置)

包名与服务类型统一为 `rm_driver` 和 `rm_driver/srv/HandControl`。`task_executor`、`rm_618` 与仿真桥接均使用此接口；左右任务节点的灵巧手客户端统一连接 `/right/control_hand`。

本工作空间的 `rm_driver` 是 PA2 RX75 驱动。机器上存在其他同名驱动时，在干净终端中按依赖顺序加载各工作空间的 `local_setup`，最后加载本工作空间。用 `ros2 pkg prefix rm_driver` 确认包来自 `qudong/install/rm_driver` 或现场使用的 `qudong/install/site/rm_driver`。桥接工作空间的 `setup` 可能影响同名包的查找顺序。

当前仿真环境可在干净 zsh 终端中按以下顺序加载：

```zsh
source /opt/ros/humble/setup.zsh
source ~/projects/rx75-manager/qudong/install/local_setup.zsh
ros2 pkg prefix rm_driver
```

## hand 配置与调用

保留原配置：Modbus 端口 `1`、设备 `1`、波特率 `115200`、超时参数 `500`，模式切换后等待 `100 ms`，动作完成后不主动关闭 Modbus 模式。

| 寄存器 | open | close |
| --- | --- | --- |
| `0x0410` | 1720 | 1000 |
| `0x0411` | 1720 | 1000 |
| `0x0412` | 1720 | 1000 |
| `0x0413` | 1720 | 900 |
| `0x0414` | 1400 | 1300 |
| `0x0415` | 875 | 1000 |

`close` 写入 `0x0413` 后等待 `1 s`，再写入最后两个寄存器。任一 SDK 写入失败会终止该次动作并由服务返回失败。

下面两条命令会实际驱动右手，仅在设备连接且允许动作时执行：

```bash
ros2 service call /right/control_hand rm_driver/srv/HandControl "{action: 'open'}"
ros2 service call /right/control_hand rm_driver/srv/HandControl "{action: 'close'}"
```

手动运行工具时显式传入目标地址：

```bash
ros2 run rm_driver hand_tool open 192.168.1.19 8080
```

调试参数按手指排序，对应关系以参考代码的注释为准：

| 手指 | 参数 | 寄存器 | `-i` 位置 |
| --- | --- | --- | --- |
| 小拇指 | `--little` | `0x0410` | 第1个 |
| 无名指 | `--ring` | `0x0411` | 第2个 |
| 中指 | `--middle` | `0x0412` | 第3个 |
| 食指 | `--index` | `0x0413` | 第4个 |
| 拇指1 | `--thumb1` | `0x0414` | 第5个 |
| 拇指2 | `--thumb2` | `0x0415` | 第6个 |

指定手指参数时，只写指定手指，其余寄存器不写入；参数可任意排列，实际按上表顺序执行。数值须为 `0..65535` 的十进制整数（寄存器编码范围，不代表已确认的手指机械行程）。

```bash
# 最新参考代码：只写拇指1 = 1720
ros2 run rm_driver hand_tool test 21.125.253.129 8080 --thumb1 1720

# 同时调试两个拇指
ros2 run rm_driver hand_tool test 21.125.253.129 8080 --thumb1 1720 --thumb2 1100

# 单独调试食指
ros2 run rm_driver hand_tool test 21.125.253.129 8080 --index 900

# 兼容 -i：小拇指、无名指、中指、食指、拇指1、拇指2
ros2 run rm_driver hand_tool test 21.125.253.129 8080 -i 1720 1720 1720 900 1000 1100
```

**默认行为已按最新参考代码调整**：不带手指参数运行 `test IP PORT` 时，只写拇指1（`0x0414`）为 `1720`，不再默认写全部六个寄存器。`-i` 必须提供六个数，不能与手指名称参数混用。

`test` 模式使用参考代码中的 Modbus 超时参数 `50`。同时选择食指和拇指时，食指写入后等待 2 秒再写拇指；只测试拇指时不等待。原有 `open` / `close` 和服务行为不变。上述命令会实际驱动灵巧手，请确认目标 IP 后执行。

## 左侧 DM 夹爪

功能已整合进 `rm_driver`，无需编译或启动独立 `rm_dm_gripper` 包。原包目录保留供参考，避免同时启动两个夹爪节点控制同一设备。左右任务节点现有的手部客户端路由未修改，需要控制夹爪的客户端应使用 `/left/control_dm_gripper`。

`rm_driver.launch.py`（以及别名 `rm_rx75_driver.launch.py`）会同时启动 `dm_gripper_control_service`。IP / TCP 端口来自 `rm_rx75_left_config.yaml`；设备号、自动初始化和开合位置见 `config/dm_gripper_config.yaml`。默认 `auto_init=true`，启动时会初始化夹爪并设置力度为 `20`。默认 `open_position=1000`、`close_position=0`，请根据实际夹爪确认或调整端点。

与右手保持相同的请求和响应格式：`string action` → `bool success, string message`。支持 `open`、`close`、`init`、`stop`。`open` / `close` 成功表示 SDK 接受位置写入，不表示夹爪已到位；实际位置和运行状态由下面的话题提供。保留原包 Modbus 配置：端口 `1`、波特率 `115200`、超时参数 `5`、设备号默认 `1`。

```zsh
# 以下调用会实际操作左侧夹爪。
ros2 service call /left/control_dm_gripper rm_driver/srv/HandControl "{action: 'open'}"
ros2 service call /left/control_dm_gripper rm_driver/srv/HandControl "{action: 'close'}"
ros2 service call /left/control_dm_gripper rm_driver/srv/HandControl "{action: 'stop'}"
ros2 service call /left/control_dm_gripper rm_driver/srv/HandControl "{action: 'init'}"
```

保留数值设置与 Trigger 服务，命名空间调整为 `/left/dm_gripper`，数值接口类型改为 `rm_driver/srv/SetValue`（请求 `int32 value`，响应 `bool success`）：

| 服务或话题 | 类型 | 用途/范围 |
| --- | --- | --- |
| `/left/dm_gripper/set_position` | `rm_driver/srv/SetValue` | 位置 `0..1000` |
| `/left/dm_gripper/set_force` | `rm_driver/srv/SetValue` | 力度 `20..100` |
| `/left/dm_gripper/set_velocity` | `rm_driver/srv/SetValue` | 速度 `0..100`，沿用原代码实际有效范围 |
| `/left/dm_gripper/init` | `std_srvs/srv/Trigger` | 初始化，最多轮询约 12 秒；设置默认力度 `20` |
| `/left/dm_gripper/stop` | `std_srvs/srv/Trigger` | 写停止寄存器，100 ms 后复位 |
| `/left/dm_gripper/position` | `std_msgs/msg/Int32` | 每 200 ms 读取当前位置 |
| `/left/dm_gripper/state` | `std_msgs/msg/Int32` | 每 200 ms 读取运行状态 |

```zsh
ros2 service call /left/dm_gripper/set_position rm_driver/srv/SetValue "{value: 500}"
ros2 service call /left/dm_gripper/set_force rm_driver/srv/SetValue "{value: 20}"
ros2 service call /left/dm_gripper/set_velocity rm_driver/srv/SetValue "{value: 50}"
ros2 topic echo /left/dm_gripper/position
ros2 topic echo /left/dm_gripper/state
```

也可单独启动夹爪服务（此时不要同时启动完整驱动 launch）：

```zsh
ros2 run rm_driver dm_gripper_control_service --ros-args \
  --params-file ~/projects/rx75-manager/qudong/src/rm_driver/config/dm_gripper_config.yaml \
  -p arm_ip:=21.125.253.128 -p tcp_port:=8080
```

数值越界或 SDK 通信失败时服务返回 `success=false`；读失败时跳过该次状态发布。初始连接失败后可通过 `init` 重新连接。初始化与轮询在同一线程串行执行，初始化期间暂停状态发布。夹爪节点保持 SDK 连接以保留状态轮询；右手服务保留原有每次请求启动子进程的方式。

## 离线回归检查

测试使用本地 SDK 替身核对实际 `hand_tool.cpp` 的寄存器顺序、等待时间、地址传递和失败返回；DM 夹爪测试使用模拟 SDK 检查初始化、停止、寄存器、参数范围和连接失败清理；启动配置测试只构造节点描述，不启动硬件。

```bash
colcon build --packages-up-to rm_driver --cmake-args -DBUILD_TESTING=ON
ctest --test-dir build/rm_driver --output-on-failure
```
