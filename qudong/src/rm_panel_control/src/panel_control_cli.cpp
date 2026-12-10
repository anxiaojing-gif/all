#include <chrono>
#include <iostream>
#include <stdexcept>
#include <string>

#include <rclcpp/rclcpp.hpp>

#include "rm_panel_control/srv/execute_control.hpp"

namespace
{

using ExecuteControl = rm_panel_control::srv::ExecuteControl;

struct Options
{
  std::string control;
  std::string current;
  std::string target;
  bool execute = false;
  std::string confirm;
};

void usage(const char *program)
{
  std::cerr << "Usage: " << program <<
    " <control> <current_state> <target_state> [--execute --confirm EXECUTE]\n"
    "Examples:\n"
    "  toggle4 up down\n"
    "  jett_bottom preop pressed\n"
    "  emerge_park 0 90\n";
}

Options parse_options(int argc, char **argv)
{
  if (argc < 4) throw std::invalid_argument("missing control or state");
  Options options{argv[1], argv[2], argv[3], false, ""};
  for (int i = 4; i < argc; ++i) {
    const std::string argument = argv[i];
    if (argument == "--execute") {
      options.execute = true;
    } else if (argument == "--confirm" && i + 1 < argc) {
      options.confirm = argv[++i];
    } else {
      throw std::invalid_argument("unknown or incomplete argument: " + argument);
    }
  }
  return options;
}

const char * action_name(uint8_t action)
{
  if (action == rm_panel_control::msg::ControlStep::MOVE_ARM) return "MOVE_ARM";
  if (action == rm_panel_control::msg::ControlStep::OPEN_GRIPPER) return "OPEN_GRIPPER";
  if (action == rm_panel_control::msg::ControlStep::HOLD_GRIPPER) return "HOLD_GRIPPER";
  return "UNKNOWN";
}

}  // namespace

int main(int argc, char **argv)
{
  Options options;
  try {
    options = parse_options(argc, argv);
  } catch (const std::exception &error) {
    std::cerr << "Error: " << error.what() << '\n';
    usage(argv[0]);
    return 2;
  }

  rclcpp::init(argc, argv);
  auto node = std::make_shared<rclcpp::Node>("panel_control_cli");
  auto client = node->create_client<ExecuteControl>("/execute_control");
  if (!client->wait_for_service(std::chrono::seconds(10))) {
    std::cerr << "Error: /execute_control is unavailable\n";
    rclcpp::shutdown();
    return 1;
  }

  auto request = std::make_shared<ExecuteControl::Request>();
  request->control_name = options.control;
  request->current_state = options.current;
  request->target_state = options.target;
  request->execute = options.execute;
  request->confirm = options.confirm;

  auto future = client->async_send_request(request);
  rclcpp::executors::SingleThreadedExecutor executor;
  executor.add_node(node);
  if (executor.spin_until_future_complete(future, std::chrono::minutes(10)) !=
    rclcpp::FutureReturnCode::SUCCESS)
  {
    std::cerr << "Error: service response timeout\n";
    rclcpp::shutdown();
    return 1;
  }

  const auto response = future.get();
  std::cout << "success: " << std::boolalpha << response->success << '\n';
  std::cout << "message: " << response->message << '\n';
  std::cout << "final_gripper_position: " << response->final_gripper_position << '\n';
  for (std::size_t i = 0; i < response->plan.steps.size(); ++i) {
    const auto &step = response->plan.steps[i];
    std::cout << i + 1 << ". " << step.name << " [" << action_name(step.action) << ']';
    if (!step.pose_name.empty()) std::cout << " pose=" << step.pose_name;
    if (step.trajectory_connect) std::cout << " connect=true";
    if (step.speed_percent > 0) std::cout << " speed=" << int(step.speed_percent) << "%";
    if (step.action != rm_panel_control::msg::ControlStep::MOVE_ARM) {
      std::cout << " gripper=" << step.gripper_target << " range=" <<
        step.gripper_min << ".." << step.gripper_max;
    }
    std::cout << '\n';
  }

  rclcpp::shutdown();
  return response->success ? 0 : 1;
}
