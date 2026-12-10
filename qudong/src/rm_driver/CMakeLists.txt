cmake_minimum_required(VERSION 3.8)
project(rm_driver)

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
find_package(std_srvs REQUIRED)
find_package(sensor_msgs REQUIRED)
find_package(geometry_msgs REQUIRED)
find_package(rm_ros_interfaces REQUIRED)
find_package(rosidl_default_generators REQUIRED)

rosidl_generate_interfaces(${PROJECT_NAME}
  "srv/HandControl.srv"
  "srv/SetValue.srv"
)
rosidl_get_typesupport_target(cpp_typesupport_target
  ${PROJECT_NAME} rosidl_typesupport_cpp)

# Keep the SDK private to this package; no /usr/local SDK installation is needed.
if(CMAKE_SYSTEM_PROCESSOR MATCHES "^(x86_64|amd64|AMD64)$")
  set(RM_SDK_ARCH linux_x86_c++_v1.1.5)
elseif(CMAKE_SYSTEM_PROCESSOR MATCHES "^(aarch64|arm64|ARM64)$")
  set(RM_SDK_ARCH linux_arm64_c++_v1.1.5)
else()
  message(FATAL_ERROR "Unsupported RealMan SDK architecture: ${CMAKE_SYSTEM_PROCESSOR}")
endif()
set(RM_API_LIBRARY "${CMAKE_CURRENT_SOURCE_DIR}/lib/${RM_SDK_ARCH}/libapi_cpp.so")

add_executable(rm_driver_node src/rm_driver.cpp)
target_include_directories(rm_driver_node PRIVATE include/rm_driver)
ament_target_dependencies(rm_driver_node
  rclcpp std_msgs sensor_msgs geometry_msgs rm_ros_interfaces)
target_link_libraries(rm_driver_node "${RM_API_LIBRARY}")

add_executable(hand_tool src/hand_tool.cpp)
target_include_directories(hand_tool PRIVATE include/rm_driver)
target_link_libraries(hand_tool "${RM_API_LIBRARY}")

add_executable(hand_control_service src/hand_control_service.cpp)
ament_target_dependencies(hand_control_service rclcpp)
target_link_libraries(hand_control_service "${cpp_typesupport_target}")

add_executable(dm_gripper_control_service src/dm_gripper_control_service.cpp)
target_include_directories(dm_gripper_control_service PRIVATE include include/rm_driver)
ament_target_dependencies(dm_gripper_control_service rclcpp std_msgs std_srvs)
target_link_libraries(dm_gripper_control_service "${RM_API_LIBRARY}" "${cpp_typesupport_target}")

set_target_properties(rm_driver_node hand_tool dm_gripper_control_service PROPERTIES
  BUILD_RPATH "${CMAKE_CURRENT_SOURCE_DIR}/lib/${RM_SDK_ARCH}"
  INSTALL_RPATH "$ORIGIN/sdk"
)

install(TARGETS rm_driver_node hand_tool hand_control_service dm_gripper_control_service
  DESTINATION lib/${PROJECT_NAME})
install(FILES "${RM_API_LIBRARY}" DESTINATION lib/${PROJECT_NAME}/sdk)
install(DIRECTORY launch config DESTINATION share/${PROJECT_NAME})
install(FILES README.md LICENSE DESTINATION share/${PROJECT_NAME})

if(BUILD_TESTING)
  enable_testing()
  find_package(Python3 REQUIRED COMPONENTS Interpreter)
  add_executable(hand_tool_test_binary src/hand_tool.cpp test/mock_rm_sdk.cpp)
  target_include_directories(hand_tool_test_binary PRIVATE include/rm_driver)
  add_test(NAME hand_tool_regression
    COMMAND "${Python3_EXECUTABLE}"
      "${CMAKE_CURRENT_SOURCE_DIR}/test/test_hand_tool.py"
      "$<TARGET_FILE:hand_tool_test_binary>")
  add_executable(dm_gripper_test_binary test/test_dm_gripper.cpp)
  target_include_directories(dm_gripper_test_binary PRIVATE include include/rm_driver)
  add_test(NAME dm_gripper_protocol COMMAND dm_gripper_test_binary)
  add_test(NAME launch_config
    COMMAND "${Python3_EXECUTABLE}"
      "${CMAKE_CURRENT_SOURCE_DIR}/test/test_launch_config.py")
endif()

ament_export_dependencies(rosidl_default_runtime)
ament_package()
