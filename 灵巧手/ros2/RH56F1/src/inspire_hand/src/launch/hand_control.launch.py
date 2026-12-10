from launch import LaunchDescription
from launch.actions import LogInfo
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration, PythonExpression
from launch_ros.actions import Node

def generate_launch_description():
    # 定义 mode 参数
    mode = LaunchConfiguration('mode')

    return LaunchDescription([
        # 启动 Hand_control_node
        Node(
            package='inspire_hand',  
            executable='Hand_control_node',  
            name='hand_control',
            parameters=[
                {'serial_port': '/dev/ttyUSB0'},   
                {'baud_rate': 115200}
            ],
            output='screen',
            condition=IfCondition(PythonExpression(["'", mode, "' == '0'"]))
        ),

        # 启动 inspire_hand_serial_topic.py
        Node(
            package='inspire_hand',
            executable='inspire_hand_serial_topic.py', 
            name='serial_topic',
            parameters=[
                {'serial_port': '/dev/ttyUSB0'},
                {'baud_rate': 115200},
                {'hand_id': 1}   
            ],
            output='screen',
            condition=IfCondition(PythonExpression(["'", mode, "' == '1'"]))
        ),
    ])

