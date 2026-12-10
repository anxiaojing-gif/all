#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import rclpy
from rclpy.node import Node
import serial
import time
from rclpy.exceptions import ROSInterruptException
from service_interfaces.msg import GetForceAct1, GetAngleAct1, TouchData1, SetAngle1, SetForce1, SetSpeed1

class InspireHandController(Node):
    def __init__(self):
        super().__init__('inspire_hand_controller')

        # 声明参数
        self.declare_parameter('serial_port', '/dev/ttyUSB0')
        self.declare_parameter('baud_rate', 115200)
        self.declare_parameter('hand_id', 1)

        # 从参数服务器获取参数
        serial_port = self.get_parameter('serial_port').get_parameter_value().string_value
        baud_rate = self.get_parameter('baud_rate').get_parameter_value().integer_value
        hand_id = self.get_parameter('hand_id').get_parameter_value().integer_value

        self.ser = self.openSerial(serial_port, baud_rate)
        self.hand_id = hand_id
        
        self.force_publisher = self.create_publisher(GetForceAct1, "force_data", 10)
        self.angle_publisher = self.create_publisher(GetAngleAct1, "angle_data", 10)
        self.touch_publisher = self.create_publisher(TouchData1, "touch_data", 10)
        self.create_subscription(SetAngle1, "set_angle_data", self.angle_callback, 10)
        self.create_subscription(SetForce1, "set_force_data", self.force_callback, 10)
        self.create_subscription(SetSpeed1, "set_speed_data", self.speed_callback, 10)

    def openSerial(self, SERIAL_PORT, BAUD_RATE):
        try:
            ser = serial.Serial(SERIAL_PORT, BAUD_RATE, timeout=0.001)
            if not ser.isOpen():
                self.get_logger().info("Serial port was not open, opening now.")
                ser.open()  # 仅在未打开时才打开
            self.get_logger().info(f"Serial port open: {SERIAL_PORT}")
            return ser
        except serial.SerialException as e:
            self.get_logger().error(f"Failed to open serial port: {e}")
            return None

    # 定义力传感器数据地址和手指 ID
    FORCE_SENSOR_RANGES = {
        1: (1070,),  # Pinky
        2: (1071,),  # Ring Finger
        3: (1072,),  # Middle Finger
        4: (1073,),  # Index Finger
        5: (1074,),  # Thumb Flexion
        6: (1075,),  # Thumb Abduction
    }

    # 定义角度传感器数据地址和手指 ID
    ANGLE_ACT_RANGES = {
        1: (1064,),  # Pinky
        2: (1065,),  # Ring Finger
        3: (1066,),  # Middle Finger
        4: (1067,),  # Index Finger
        5: (1068,),  # Thumb Flexion
        6: (1069,),  # Thumb Abduction
    }

    # 定义设置角度的地址和手指 ID
    ANGLE_SET_RANGES = {
        1: (1040,),  # Pinky
        2: (1041,),  # Ring Finger
        3: (1042,),  # Middle Finger
        4: (1043,),  # Index Finger
        5: (1044,),  # Thumb Flexion
        6: (1045,),  # Thumb Abduction
    }

    # 定义设置力的地址和手指 ID
    FORCE_SET_RANGES = {
        1: (1046,),  # Pinky
        2: (1047,),  # Ring Finger
        3: (1048,),  # Middle Finger
        4: (1049,),  # Index Finger
        5: (1050,),  # Thumb Flexion
        6: (1051,),  # Thumb Abduction
    }

    # 定义设置速度的地址和手指 ID
    SPEED_SET_RANGES = {
        1: (1052,),  # Pinky
        2: (1053,),  # Ring Finger
        3: (1054,),  # Middle Finger
        4: (1055,),  # Index Finger
        5: (1056,),  # Thumb Flexion
        6: (1057,),  # Thumb Abduction
    }

    # 创建字典映射手指ID到名称
    FINGER_NAMES = {
        1: "Pinky",
        2: "Ring Finger",
        3: "Middle Finger",
        4: "Index Finger",
        5: "Thumb Flexion",
        6: "Thumb Abduction",
    }

    def readRegister(self, address, length):
        if address < 0 or length <= 0:
            self.get_logger().error("Invalid address or length for reading register.")
            return []

        bytes = [0xEB, 0x90]  # 帧头
        bytes.append(self.hand_id)  # id
        bytes.append(0x04)  # 固定字节
        bytes.append(0x11)  # cmd 读寄存器命令标志
        bytes.append(address & 0xFF)  # 寄存器起始地址低八位
        bytes.append((address >> 8) & 0xFF)  # 寄存器起始地址高八位
        bytes.append(length)
        checksum = sum(bytes[2:]) & 0xFF  # 计算校验和
        bytes.append(checksum)  # 低八位校验和

        self.get_logger().info(f"Sending to serial: {[hex(b) for b in bytes]}")
        self.ser.write(bytes)  # 向串口写入数据
        time.sleep(0.001)  # 延时1ms
        recv = self.ser.read_all()  # 从端口读字节数据

        if len(recv) == 0:  # 如果返回的数据长度为0，直接返回
            return []

        num = (recv[3] & 0xFF) - 3  # 寄存器数据所返回的数量
        if num <= 0 or len(recv) < 7 + num:  # 检查数量有效性和接收数据长度
            self.get_logger().error("Invalid data length or count.")
            return []

        val = [recv[7 + i] for i in range(num)]  # 提取寄存器值

        # 处理有符号整数
        val_act = []
        for i in range(6):
            if 2 * i + 1 < len(val):  # 确保不会超出范围
                value_act = (val[2 * i] & 0xFF) + ((val[1 + 2 * i] & 0xFF) << 8)
                if value_act > 32767:
                    value_act -= 65536
                val_act.append(value_act)
            else:
                self.get_logger().warn(f"数据不足，无法处理索引 {i} 的值")
                break

        self.get_logger().info('读到的值依次为：%s' % ' '.join(map(str, val_act)))
        return val_act

    def writeRegister(self, address, val):
        bytes = [0xEB, 0x90]  # 帧头
        bytes.append(self.hand_id)  # id
        bytes.append(12 + 3)  # len
        bytes.append(0x12)  # cmd 写寄存器命令标志
        bytes.append(address & 0xFF)  # 寄存器起始地址低八位
        bytes.append((address >> 8) & 0xFF)  # 寄存器起始地址高八位
        bytes.extend(val)  # 添加要写入的值
        checksum = sum(bytes[2:]) & 0xFF  # 计算校验和
        bytes.append(checksum)  # 低八位校验和
        self.get_logger().info(f"Sending to serial: {[hex(b) for b in bytes]}")
        self.ser.write(bytes)  # 向串口写入数据
        time.sleep(0.001)  # 延时1ms
        self.ser.read_all()  # 把返回帧读掉，不处理

    def readTouchData(self):  # 读取触觉数据
        # 发送指令
        cmd = bytes([0xEB, 0x90, 0x01, 0x04, 0x11, 0xB8, 0x0B, 0x44, 0x1D])
        self.get_logger().info("发送触觉读取指令: %s" % [hex(b) for b in cmd])
        self.ser.write(cmd)
        time.sleep(0.025)  # 延时25ms接收数据
        recv = self.ser.read_all()
        
        # 如果没有读取到数据，直接返回空
        if not recv or len(recv) < 68:
            self.get_logger().warning("未读取到触觉数据")
            return None, None
    
        # 打印原始响应
        self.get_logger().info("原始响应数据: %s" % recv)
    
        # 定位触觉数据起始位置（0xB8 0x0B）
        max_attempts = 5
        start_idx = None
        for attempt in range(max_attempts):
            try:
                start_idx = recv.index(0xB8)
                if recv[start_idx + 1] == 0x0B:
                    data_start = start_idx + 2
                    break  # 找到数据，退出循环
                else:
                    self.get_logger().warn(f"定位尝试 {attempt + 1}: 未找到预期的B8 0B")
            except ValueError:
                self.get_logger().warn(f"定位尝试 {attempt + 1}: 未找到触觉数据地址 B8 0B")

            time.sleep(0.01)  # 延迟后重试


        if start_idx is None:
            self.get_logger().error("未找到触觉数据地址 B8 0B!!")
            return None, None

        # 五个手指名称
        fingers = ['little', 'ring', 'middle', 'index', 'thumb']
        finger_results = {}

        for i, finger in enumerate(fingers):
            base_idx = data_start + i * 10  # 每组10个字节

            # 读取10个字节
            bytes_data = recv[base_idx:base_idx + 10]  

            # 组合手指数据
            data_bytes = [
                (bytes_data[j] | (bytes_data[j + 1] << 8)) for j in range(0, 6, 2)  # 低字节在前
            ]
    
            # 24位接近觉数据
            combined_value = (bytes_data[6] | (bytes_data[7] << 8) | (bytes_data[8] << 16))
            data_bytes.append(combined_value)

            self.get_logger().info(f"{finger} 数据: {data_bytes}")

            finger_results[finger] = data_bytes

        # 提取掌心部分的18个字节，组成9个数据
        plam_results = {}
        plam_start_idx = data_start + len(fingers) * 10  

        if plam_start_idx + 17 < len(recv):  # 确保有足够的字节
            plam_data = []
            for j in range(18):
                plam_byte = recv[plam_start_idx + j]
                plam_data.append(plam_byte)

            # 将18个字节组合成9个数据，每2个字节组合成1个数据
            for j in range(9):
                b0 = plam_data[j * 2]      # 低字节
                b1 = plam_data[j * 2 + 1]  # 高字节
                plam_value = (b0 | (b1 << 8))  # 组合为一个16位整数
                plam_results[f'plam_data_{j + 1}'] = plam_value  # plam_data_1-3(掌左)，plam_data_4-6(掌中)，plam_data_7-9(掌右)。
                self.get_logger().info(f"plam数据 plam_data_{j + 1}: {plam_value}")

        else:
            self.get_logger().warn("掌心数据超出边界，无法读取")

        # 返回数据字典，包括五指和掌心
        self.ser.read_all() #清除残余数据
        return finger_results, plam_results

    def publish_data(self):
        start_time = time.time()

        # 读取实际受力并发布数据
        if self.force_publisher.get_subscription_count() > 0:
            force_data_msg = GetForceAct1()
            force_data_msg.finger_ids = []
            force_data_msg.force_values = []
            force_data_msg.finger_names = []

            for finger_id, (address,) in self.FORCE_SENSOR_RANGES.items():
                force_values = self.readRegister(address, 12)

                if isinstance(force_values, list) and len(force_values) == 6 and all(
                        isinstance(v, int) for v in force_values):
                    force_data_msg.finger_ids.extend(range(finger_id, finger_id + 6))
                    force_data_msg.force_values.extend(force_values)
                    force_data_msg.finger_names.extend(
                        [self.FINGER_NAMES.get(fid, "Unknown Finger") for fid in range(finger_id, finger_id + 6)])
                    break
                else:
                    self.get_logger().error("读取的值不是有效的整数，无法发布数据。")

            self.force_publisher.publish(force_data_msg)
            self.get_logger().info(f"已发布力数据，读取频率: {1 / (time.time() - start_time):.2f} Hz")

        # 读取实际角度并发布数据
        if self.angle_publisher.get_subscription_count() > 0:
            angle_data_msg = GetAngleAct1()
            angle_data_msg.finger_ids = []
            angle_data_msg.angle_values = []
            angle_data_msg.finger_names = []

            for finger_id, (address,) in self.ANGLE_ACT_RANGES.items():
                angle_values = self.readRegister(address, 12)

                if isinstance(angle_values, list) and len(angle_values) == 6 and all(
                        isinstance(v, int) for v in angle_values):
                    angle_data_msg.finger_ids.extend(range(finger_id, finger_id + 6))
                    angle_data_msg.angle_values.extend(angle_values)
                    angle_data_msg.finger_names.extend(
                        [self.FINGER_NAMES.get(fid, "Unknown Finger") for fid in range(finger_id, finger_id + 6)])
                    break
                else:
                    self.get_logger().error("读取的值不是有效的整数，无法发布数据。")

            self.angle_publisher.publish(angle_data_msg)
            self.get_logger().info(f"已发布角度数据，读取频率: {1 / (time.time() - start_time):.2f} Hz")

        # 读取触觉数据并发布                   打印五指和掌心触觉数据（法向力、切向力、切向力方向（顺时针360度，无接触时返回65535）、接近觉（0-16000000））
        if self.touch_publisher.get_subscription_count() > 0:
            touch_data_values, palm_data = self.readTouchData()
            if touch_data_values is None or palm_data is None:
                self.get_logger().warning("未读取到触觉数据，跳过触觉话题发布")
                return
            
            touch_data_msg = TouchData1()
            touch_data_msg.finger_forces = [touch_data_values[finger][0] for finger in ['little', 'ring', 'middle', 'index', 'thumb']]
            touch_data_msg.finger_tangentials = [touch_data_values[finger][1] for finger in ['little', 'ring', 'middle', 'index', 'thumb']]
            touch_data_msg.finger_angles = [touch_data_values[finger][2] for finger in ['little', 'ring', 'middle', 'index', 'thumb']]
            touch_data_msg.finger_proximity =  [touch_data_values[finger][3] for finger in ['little', 'ring', 'middle', 'index', 'thumb']]

             # 填充掌心数据
            touch_data_msg.plam_data = [palm_data.get(f'plam_data_{i + 1}', 0) for i in range(9)]

            self.touch_publisher.publish(touch_data_msg)
            self.get_logger().info("已发布触觉数据")
            self.get_logger().info(f"已发布触觉数据，读取频率: {1 / (time.time() - start_time):.2f} Hz")

    def angle_callback(self, msg):
        """接收设置角度的消息并写入相应的寄存器。"""
        values_to_write = []
        
        for finger_id, angle in zip(msg.finger_ids, msg.angles):
            if 900 <= angle <= 1740:  # 确保角度在900到1740之间
                low_byte = angle & 0xFF          # 低字节
                high_byte = (angle >> 8) & 0xFF   # 高字节
                values_to_write.extend([low_byte, high_byte]) 
            else:
                self.get_logger().warn(f"未找到手指 ID {finger_id} 的地址")
                    
        first_finger_id, (first_address,) = next(iter(self.ANGLE_SET_RANGES.items()))

        if first_address is not None:
            self.writeRegister(first_address, values_to_write)

    def force_callback(self, msg):
        """接收设置力阈值的消息并写入相应的寄存器。"""
        values_to_write = []

        for finger_id, force in zip(msg.finger_ids, msg.forces):
            if 0 <= force <= 12000:  # 确保力阈值在0到12000之间
                low_byte = force & 0xFF  # 低字节
                high_byte = (force >> 8) & 0xFF  # 高字节
                values_to_write.extend([low_byte, high_byte])
            else:
                self.get_logger().warn(f"未找到手指 ID {finger_id} 的地址")

        first_finger_id, (first_address,) = next(iter(self.FORCE_SET_RANGES.items()))

        if first_address is not None:
            self.writeRegister(first_address, values_to_write)

    def speed_callback(self, msg):
        """接收设置速度的消息并写入相应的寄存器。"""
        values_to_write = []

        for finger_id, speed in zip(msg.finger_ids, msg.speeds):
            if 0 <= speed <= 4000:  # 确保速度在0到4000之间
                low_byte = speed & 0xFF  # 低字节
                high_byte = (speed >> 8) & 0xFF  # 高字节
                values_to_write.extend([low_byte, high_byte])
            else:
                self.get_logger().warn(f"未找到手指 ID {finger_id} 的地址")

        first_finger_id, (first_address,) = next(iter(self.SPEED_SET_RANGES.items()))

        if first_address is not None:
            self.writeRegister(first_address, values_to_write)

def main():
    rclpy.init()

    # 创建节点
    controller = InspireHandController()

    rate = controller.create_rate(50)  # 设置循环频率为50Hz
    try:
        while rclpy.ok():
            controller.publish_data()
            rclpy.spin_once(controller)  
    except KeyboardInterrupt:
        pass  
    except Exception as e:
        controller.get_logger().error(f"主程序运行时发生异常: {e}")
    finally:
        controller.ser.close()

if __name__ == "__main__":
    main()
