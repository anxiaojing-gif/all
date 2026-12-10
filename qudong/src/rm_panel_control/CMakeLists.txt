cmake_minimum_required(VERSION 3.8)
project(rm_panel_control)

if(NOT CMAKE_CXX_STANDARD)
  set(CMAKE_CXX_STANDARD 14)
endif()
set(CMAKE_CXX_STANDARD_REQUIRED ON)

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

find_package(ament_cmake REQUIRED)
find_package(rclcpp REQUIRED)
find_package(std_msgs REQUIRED)
find_package(rm_ros_interfaces REQUIRED)
find_package(rm_driver REQUIRED)
find_package(rosidl_default_generators REQUIRED)
find_package(ament_index_cpp REQUIRED)
find_package(yaml-cpp REQUIRED)

rosidl_generate_interfaces(${PROJECT_NAME}
  "msg/ControlStep.msg"
  "msg/ControlCommand.msg"
  "srv/ExecuteControl.srv"
)
rosidl_get_typesupport_target(cpp_typesupport_target
  ${PROJECT_NAME} rosidl_typesupport_cpp)

add_executable(panel_control src/panel_control.cpp src/control_plan.cpp)
target_include_directories(panel_control PRIVATE include)
ament_target_dependencies(panel_control
  rclcpp std_msgs rm_ros_interfaces rm_driver ament_index_cpp)
target_link_libraries(panel_control "${cpp_typesupport_target}" yaml-cpp)

add_executable(panel_control_cli src/panel_control_cli.cpp)
ament_target_dependencies(panel_control_cli rclcpp)
target_link_libraries(panel_control_cli "${cpp_typesupport_target}")

install(TARGETS panel_control panel_control_cli DESTINATION lib/${PROJECT_NAME})
install(DIRECTORY launch config DESTINATION share/${PROJECT_NAME})
install(FILES README.md DESTINATION share/${PROJECT_NAME})

if(BUILD_TESTING)
  enable_testing()
  find_package(Python3 REQUIRED COMPONENTS Interpreter)
  add_executable(control_plan_test_binary
    test/test_control_plan.cpp src/control_plan.cpp)
  target_include_directories(control_plan_test_binary PRIVATE include)
  target_link_libraries(control_plan_test_binary yaml-cpp)
  add_test(NAME control_plan_test
    COMMAND control_plan_test_binary
      "${CMAKE_CURRENT_SOURCE_DIR}/config/control_workflows.yaml")
  add_test(NAME launch_config
    COMMAND "${Python3_EXECUTABLE}"
      "${CMAKE_CURRENT_SOURCE_DIR}/test/test_launch_config.py"
      "${CMAKE_CURRENT_SOURCE_DIR}/..")
endif()

ament_export_dependencies(rosidl_default_runtime)
ament_package()
