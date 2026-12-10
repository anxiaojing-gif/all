#include <atomic>
#include <chrono>
#include <condition_variable>
#include <functional>
#include <memory>
#include <mutex>
#include <stdexcept>
#include <string>
#include <thread>

#include <ament_index_cpp/get_package_share_directory.hpp>
#include <rclcpp/executors/multi_threaded_executor.hpp>
#include <rclcpp/rclcpp.hpp>
#include <rm_ros_interfaces/msg/movej.hpp>
#include <std_msgs/msg/bool.hpp>
#include <std_msgs/msg/empty.hpp>
#include <std_msgs/msg/int32.hpp>

#include "rm_driver/srv/set_value.hpp"
#include "rm_panel_control/control_plan.hpp"
#include "rm_panel_control/msg/control_command.hpp"
#include "rm_panel_control/msg/control_step.hpp"
#include "rm_panel_control/srv/execute_control.hpp"

namespace rm_panel_control
{
namespace
{

using SetValue = rm_driver::srv::SetValue;
using ExecuteControl = rm_panel_control::srv::ExecuteControl;
using ControlCommand = rm_panel_control::msg::ControlCommand;
using ControlStep = rm_panel_control::msg::ControlStep;
using namespace std::chrono_literals;

ControlCommand to_message(const WorkflowPlan &plan)
{
  ControlCommand message;
  message.control_name = plan.control_name;
  message.current_state = plan.current_state;
  message.target_state = plan.target_state;
  message.steps.reserve(plan.steps.size());
  for (const auto &source : plan.steps) {
    ControlStep step;
    step.name = source.name;
    step.pose_name = source.pose_name;
    step.joints_rad = source.joints_rad;
    step.gripper_target = source.gripper_target;
    step.gripper_min = source.gripper_min;
    step.gripper_max = source.gripper_max;
    step.allow_contact_stop = source.allow_contact_stop;
    step.speed_percent = source.speed_percent;
    step.trajectory_connect = source.trajectory_connect;
    switch (source.action) {
      case StepAction::MOVE_ARM:
        step.action = ControlStep::MOVE_ARM;
        break;
      case StepAction::OPEN_GRIPPER:
        step.action = ControlStep::OPEN_GRIPPER;
        break;
      case StepAction::HOLD_GRIPPER:
        step.action = ControlStep::HOLD_GRIPPER;
        break;
    }
    message.steps.push_back(std::move(step));
  }
  return message;
}

}  // namespace

class PanelControlNode : public rclcpp::Node
{
public:
  PanelControlNode() : Node("panel_control")
  {
    const std::string share = ament_index_cpp::get_package_share_directory("rm_panel_control");
    const std::string config_file = declare_parameter<std::string>(
      "config_file", share + "/config/control_workflows.yaml");
    catalog_ = std::make_unique<ControlCatalog>(ControlCatalog::load(config_file));

    execute_group_ = create_callback_group(rclcpp::CallbackGroupType::Reentrant);
    io_group_ = create_callback_group(rclcpp::CallbackGroupType::Reentrant);
    rclcpp::SubscriptionOptions io_options;
    io_options.callback_group = io_group_;

    const auto &arm = catalog_->arm();
    movej_pub_ = create_publisher<rm_ros_interfaces::msg::Movej>(
      arm.movej_topic, rclcpp::ParametersQoS());
    movej_result_sub_ = create_subscription<std_msgs::msg::Bool>(
      arm.movej_result_topic, rclcpp::ParametersQoS(),
      std::bind(&PanelControlNode::movej_result, this, std::placeholders::_1),
      io_options);
    stop_pub_ = create_publisher<std_msgs::msg::Empty>(
      arm.stop_topic, rclcpp::ParametersQoS());
    stop_result_sub_ = create_subscription<std_msgs::msg::Bool>(
      arm.stop_result_topic, rclcpp::ParametersQoS(),
      std::bind(&PanelControlNode::stop_result, this, std::placeholders::_1),
      io_options);

    const auto &gripper = catalog_->gripper();
    gripper_position_pub_ = create_subscription<std_msgs::msg::Int32>(
      gripper.position_topic, 10,
      std::bind(&PanelControlNode::gripper_position, this, std::placeholders::_1),
      io_options);
    gripper_position_client_ = create_client<SetValue>(gripper.position_service);
    gripper_force_client_ = create_client<SetValue>(gripper.force_service);
    gripper_velocity_client_ = create_client<SetValue>(gripper.velocity_service);
    plan_pub_ = create_publisher<ControlCommand>("/panel_control/command_plan", 10);
    execute_srv_ = create_service<ExecuteControl>(
      "/execute_control",
      std::bind(&PanelControlNode::execute, this, std::placeholders::_1, std::placeholders::_2),
      rmw_qos_profile_services_default, execute_group_);

    RCLCPP_INFO(get_logger(), "Loaded control workflow: %s", config_file.c_str());
    RCLCPP_INFO(get_logger(), "Execute service: %s", execute_srv_->get_service_name());
  }

private:
  void movej_result(const std_msgs::msg::Bool::SharedPtr message)
  {
    std::lock_guard<std::mutex> lock(move_mutex_);
    movej_result_ = message->data;
    movej_done_ = true;
    move_cv_.notify_all();
  }

  void stop_result(const std_msgs::msg::Bool::SharedPtr message)
  {
    std::lock_guard<std::mutex> lock(stop_mutex_);
    stop_result_ = message->data;
    stop_done_ = true;
    stop_cv_.notify_all();
  }

  void gripper_position(const std_msgs::msg::Int32::SharedPtr message)
  {
    std::lock_guard<std::mutex> lock(gripper_mutex_);
    gripper_position_ = message->data;
    gripper_received_ = std::chrono::steady_clock::now();
    gripper_cv_.notify_all();
  }

  void execute(
    const std::shared_ptr<ExecuteControl::Request> request,
    std::shared_ptr<ExecuteControl::Response> response)
  {
    response->success = false;
    response->final_gripper_position = -1;
    bool workflow_started = false;
    try {
      const WorkflowPlan plan = catalog_->build_plan(
        request->control_name, request->current_state, request->target_state);
      response->plan = to_message(plan);
      plan_pub_->publish(response->plan);
      if (!request->execute) {
        response->success = true;
        response->message = "Dry run: plan generated; no device command sent.";
        return;
      }
      if (request->confirm != "EXECUTE") {
        throw std::invalid_argument("execute=true requires confirm='EXECUTE'");
      }
      bool expected = false;
      if (!busy_.compare_exchange_strong(expected, true)) {
        throw std::runtime_error("another control workflow is already running");
      }
      struct BusyGuard
      {
        std::atomic<bool> &busy;
        ~BusyGuard() {busy.store(false);}
      } guard{busy_};

      execute_plan(plan, workflow_started);
      response->success = true;
      response->message = "Control workflow completed.";
      std::lock_guard<std::mutex> lock(gripper_mutex_);
      response->final_gripper_position = gripper_position_;
    } catch (const std::exception &error) {
      response->message = error.what();
      if (workflow_started) {
        try {
          stop_arm();
          response->message += "; stop acknowledged, confirm physical standstill onsite";
        } catch (const std::exception &stop_error) {
          response->message += std::string("; stop unconfirmed: ") + stop_error.what() +
            "; use onsite emergency stop";
        }
      }
      RCLCPP_ERROR(get_logger(), "Control workflow failed: %s", error.what());
    }
  }

  void execute_plan(const WorkflowPlan &plan, bool &workflow_started)
  {
    configure_gripper();
    workflow_started = true;
    for (const auto &step : plan.steps) {
      RCLCPP_INFO(get_logger(), "[%s] %s", plan.control_name.c_str(), step.name.c_str());
      if (step.action == StepAction::MOVE_ARM) {
        move_arm(step);
      } else {
        move_gripper(step);
      }
    }
  }

  void move_arm(const PlannedStep &step)
  {
    const auto deadline = std::chrono::steady_clock::now() + 3s;
    while (movej_pub_->get_subscription_count() < 1) {
      if (std::chrono::steady_clock::now() >= deadline) {
        throw std::runtime_error("MoveJ driver subscriber is unavailable");
      }
      std::this_thread::sleep_for(50ms);
    }
    if (count_publishers(catalog_->arm().movej_result_topic) != 1) {
      throw std::runtime_error("MoveJ result publisher is missing or ambiguous");
    }
    rm_ros_interfaces::msg::Movej command;
    command.joint.assign(step.joints_rad.begin(), step.joints_rad.end());
    command.speed = step.speed_percent > 0 ?
      step.speed_percent : catalog_->arm().speed_percent;
    command.block = true;
    command.trajectory_connect = step.trajectory_connect ? 1 : 0;
    command.dof = 7;
    {
      std::lock_guard<std::mutex> lock(move_mutex_);
      movej_done_ = false;
      movej_result_ = false;
    }
    movej_pub_->publish(command);
    std::unique_lock<std::mutex> lock(move_mutex_);
    const auto timeout = std::chrono::duration<double>(catalog_->arm().move_timeout_sec);
    if (!move_cv_.wait_for(lock, timeout, [this]() {return movej_done_;})) {
      throw std::runtime_error("MoveJ result timeout for " + step.pose_name);
    }
    if (!movej_result_) throw std::runtime_error("MoveJ rejected or failed for " + step.pose_name);
  }

  void configure_gripper()
  {
    if (!gripper_position_client_->wait_for_service(service_timeout())) {
      throw std::runtime_error("DM gripper position service is unavailable");
    }
    if (!gripper_force_client_->wait_for_service(service_timeout())) {
      throw std::runtime_error("DM gripper force service is unavailable");
    }
    if (!gripper_velocity_client_->wait_for_service(service_timeout())) {
      throw std::runtime_error("DM gripper velocity service is unavailable");
    }
    std::unique_lock<std::mutex> lock(gripper_mutex_);
    if (!gripper_cv_.wait_for(
        lock, std::chrono::duration<double>(catalog_->gripper().feedback_timeout_sec),
        [this]() {return gripper_received_.time_since_epoch().count() != 0;}))
    {
      throw std::runtime_error("DM gripper position feedback is unavailable");
    }
    lock.unlock();
    if (!retry_gripper_setting(gripper_force_client_, catalog_->gripper().force) ||
      !retry_gripper_setting(gripper_velocity_client_, catalog_->gripper().velocity))
    {
      throw std::runtime_error("failed to configure gripper force or velocity");
    }
  }

  bool retry_gripper_setting(
    const rclcpp::Client<SetValue>::SharedPtr &client, int value)
  {
    for (int attempt = 0; attempt < 3; ++attempt) {
      if (set_gripper_value(client, value)) return true;
      std::this_thread::sleep_for(200ms);
    }
    return false;
  }

  bool set_gripper_value(const rclcpp::Client<SetValue>::SharedPtr &client, int value)
  {
    auto request = std::make_shared<SetValue::Request>();
    request->value = value;
    auto future = client->async_send_request(request);
    if (future.wait_for(service_timeout()) != std::future_status::ready) return false;
    const auto response = future.get();
    return response && response->success;
  }

  void move_gripper(const PlannedStep &step)
  {
    if (!set_gripper_value(gripper_position_client_, step.gripper_target)) {
      throw std::runtime_error("DM gripper rejected target " +
        std::to_string(step.gripper_target));
    }
    const auto command_time = std::chrono::steady_clock::now();
    const auto deadline = command_time +
      std::chrono::duration<double>(catalog_->gripper().feedback_timeout_sec);
    int last = -1;
    auto stable_since = command_time;
    std::unique_lock<std::mutex> lock(gripper_mutex_);
    while (std::chrono::steady_clock::now() < deadline) {
      gripper_cv_.wait_for(lock, 100ms);
      if (gripper_received_ < command_time) continue;
      const int position = gripper_position_;
      if (position >= step.gripper_min && position <= step.gripper_max) {
        RCLCPP_INFO(get_logger(), "Gripper reached %d", position);
        return;
      }
      if (step.allow_contact_stop) {
        if (position != last) {
          last = position;
          stable_since = std::chrono::steady_clock::now();
        } else if (std::chrono::steady_clock::now() - stable_since >=
          std::chrono::duration<double>(catalog_->gripper().contact_stable_sec))
        {
          RCLCPP_WARN(
            get_logger(), "Gripper stopped at %d outside %d..%d; accepted as contact stop",
            position, step.gripper_min, step.gripper_max);
          return;
        }
      }
    }
    throw std::runtime_error(
      "DM gripper did not reach target " + std::to_string(step.gripper_target));
  }

  void stop_arm()
  {
    try {
      if (stop_pub_->get_subscription_count() < 1 ||
        count_publishers(catalog_->arm().stop_result_topic) != 1)
      {
        throw std::runtime_error("stop interface unavailable");
      }
      {
        std::lock_guard<std::mutex> lock(stop_mutex_);
        stop_done_ = false;
        stop_result_ = false;
      }
      stop_pub_->publish(std_msgs::msg::Empty());
      std::unique_lock<std::mutex> lock(stop_mutex_);
      if (!stop_cv_.wait_for(lock, 2s, [this]() {return stop_done_;}) || !stop_result_) {
        throw std::runtime_error("stop unconfirmed");
      }
      RCLCPP_WARN(get_logger(), "Stop acknowledged; confirm physical standstill onsite.");
    } catch (const std::exception &error) {
      RCLCPP_ERROR(
        get_logger(), "Workflow stopped with unconfirmed motion stop: %s; use onsite emergency stop",
        error.what());
      throw;
    }
  }

  std::chrono::duration<double> service_timeout() const
  {
    return std::chrono::duration<double>(catalog_->gripper().service_timeout_sec);
  }

  std::unique_ptr<ControlCatalog> catalog_;
  rclcpp::CallbackGroup::SharedPtr execute_group_, io_group_;
  rclcpp::Publisher<rm_ros_interfaces::msg::Movej>::SharedPtr movej_pub_;
  rclcpp::Subscription<std_msgs::msg::Bool>::SharedPtr movej_result_sub_;
  rclcpp::Publisher<std_msgs::msg::Empty>::SharedPtr stop_pub_;
  rclcpp::Subscription<std_msgs::msg::Bool>::SharedPtr stop_result_sub_;
  rclcpp::Subscription<std_msgs::msg::Int32>::SharedPtr gripper_position_pub_;
  rclcpp::Client<SetValue>::SharedPtr gripper_position_client_;
  rclcpp::Client<SetValue>::SharedPtr gripper_force_client_;
  rclcpp::Client<SetValue>::SharedPtr gripper_velocity_client_;
  rclcpp::Publisher<ControlCommand>::SharedPtr plan_pub_;
  rclcpp::Service<ExecuteControl>::SharedPtr execute_srv_;

  std::atomic<bool> busy_{false};
  std::mutex move_mutex_, stop_mutex_, gripper_mutex_;
  std::condition_variable move_cv_, stop_cv_, gripper_cv_;
  bool movej_done_ = false, movej_result_ = false;
  bool stop_done_ = false, stop_result_ = false;
  int gripper_position_ = -1;
  std::chrono::steady_clock::time_point gripper_received_{};
};

}  // namespace rm_panel_control

int main(int argc, char **argv)
{
  rclcpp::init(argc, argv);
  auto node = std::make_shared<rm_panel_control::PanelControlNode>();
  rclcpp::executors::MultiThreadedExecutor executor(rclcpp::ExecutorOptions(), 4);
  executor.add_node(node);
  executor.spin();
  rclcpp::shutdown();
  return 0;
}
