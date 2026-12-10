#include "rm_panel_control/control_plan.hpp"

#include <algorithm>
#include <cmath>
#include <cctype>
#include <stdexcept>

#include <yaml-cpp/yaml.h>

namespace rm_panel_control
{
namespace
{

std::string lower(std::string value)
{
  std::transform(value.begin(), value.end(), value.begin(),
    [](unsigned char c) {return static_cast<char>(std::tolower(c));});
  return value;
}

std::string text(const YAML::Node &node, const char *key, const std::string &fallback = "")
{
  return node[key] ? node[key].as<std::string>() : fallback;
}

int integer(const YAML::Node &node, const char *key, int fallback)
{
  return node[key] ? node[key].as<int>() : fallback;
}

double number(const YAML::Node &node, const char *key, double fallback)
{
  return node[key] ? node[key].as<double>() : fallback;
}

bool flag(const YAML::Node &node, const char *key, bool fallback)
{
  return node[key] ? node[key].as<bool>() : fallback;
}

std::unordered_map<std::string, std::string> string_map(
  const YAML::Node &node, const char *key)
{
  std::unordered_map<std::string, std::string> result;
  if (!node[key]) return result;
  if (!node[key].IsMap()) throw std::invalid_argument(std::string(key) + " must be a map");
  for (const auto &item : node[key]) {
    result.emplace(item.first.as<std::string>(), item.second.as<std::string>());
  }
  return result;
}

std::array<double, 7> parse_joints(const YAML::Node &node, const std::string &name)
{
  if (!node.IsSequence() || node.size() != 7) {
    throw std::invalid_argument("pose " + name + " must contain seven joint angles");
  }
  std::array<double, 7> result{};
  for (std::size_t i = 0; i < result.size(); ++i) {
    result[i] = node[i].as<double>();
    if (!std::isfinite(result[i]) || std::abs(result[i]) > 3.15) {
      throw std::invalid_argument("pose " + name + " has an invalid joint angle");
    }
  }
  return result;
}

std::string state_pose(const ControlDefinition &control, const std::string &state)
{
  if (state == "up") return control.up;
  if (state == "down") return control.down;
  throw std::invalid_argument("state must be up or down");
}

}  // namespace

std::string normalize_control_name(const std::string &value)
{
  std::string key = lower(value);
  key.erase(std::remove_if(key.begin(), key.end(),
    [](unsigned char c) {return std::isspace(c) != 0;}), key.end());
  if (key == "launchbar" || key == "launch_bar") return "launch_bar";
  if (key == "ldg") return "LDG";
  if (key == "flap") return "FLAP";
  if (key == "landinggear" || key == "landing_gear") return "landing_gear";
  if (key == "jett" || key == "jettbottom" || key == "jett_bottom") return "jett_bottom";
  if (key == "emerge" || key == "emergepark" || key == "emerge_park") return "emerge_park";
  const std::string *prefix = nullptr;
  const std::string toggle = "toggle";
  const std::string toogle = "toogle";
  if (key.rfind(toggle, 0) == 0) prefix = &toggle;
  else if (key.rfind(toogle, 0) == 0) prefix = &toogle;
  std::string suffix = prefix ? key.substr(prefix->size()) : key;
  suffix.erase(std::remove(suffix.begin(), suffix.end(), '_'), suffix.end());
  if (!suffix.empty() && std::all_of(suffix.begin(), suffix.end(),
      [](unsigned char c) {return std::isdigit(c) != 0;}) && suffix.size() == 1)
  {
    return "toggle" + suffix;
  }
  throw std::invalid_argument("unsupported control: " + value);
}

ControlCatalog ControlCatalog::load(const std::string &path)
{
  const YAML::Node root = YAML::LoadFile(path);
  if (!root["schema_version"] || root["schema_version"].as<int>() != 1) {
    throw std::invalid_argument("control workflow schema_version must be 1");
  }
  ControlCatalog catalog;
  const auto arm = root["arm"];
  const auto gripper = root["gripper"];
  if (!arm || !gripper || !root["poses"] || !root["controls"]) {
    throw std::invalid_argument("control workflow requires arm, gripper, poses and controls");
  }
  catalog.arm_.movej_topic = text(arm, "movej_topic", catalog.arm_.movej_topic);
  catalog.arm_.movej_result_topic = text(
    arm, "movej_result_topic", catalog.arm_.movej_result_topic);
  catalog.arm_.stop_topic = text(arm, "stop_topic", catalog.arm_.stop_topic);
  catalog.arm_.stop_result_topic = text(
    arm, "stop_result_topic", catalog.arm_.stop_result_topic);
  catalog.arm_.speed_percent = integer(arm, "speed_percent", catalog.arm_.speed_percent);
  catalog.arm_.move_timeout_sec = number(
    arm, "move_timeout_sec", catalog.arm_.move_timeout_sec);
  catalog.gripper_.position_service = text(
    gripper, "position_service", catalog.gripper_.position_service);
  catalog.gripper_.force_service = text(
    gripper, "force_service", catalog.gripper_.force_service);
  catalog.gripper_.velocity_service = text(
    gripper, "velocity_service", catalog.gripper_.velocity_service);
  catalog.gripper_.position_topic = text(
    gripper, "position_topic", catalog.gripper_.position_topic);
  catalog.gripper_.force = integer(gripper, "force", catalog.gripper_.force);
  catalog.gripper_.velocity = integer(gripper, "velocity", catalog.gripper_.velocity);
  catalog.gripper_.service_timeout_sec = number(
    gripper, "service_timeout_sec", catalog.gripper_.service_timeout_sec);
  catalog.gripper_.feedback_timeout_sec = number(
    gripper, "feedback_timeout_sec", catalog.gripper_.feedback_timeout_sec);
  catalog.gripper_.contact_stable_sec = number(
    gripper, "contact_stable_sec", catalog.gripper_.contact_stable_sec);
  if (catalog.arm_.speed_percent < 1 || catalog.arm_.speed_percent > 10 ||
    catalog.arm_.move_timeout_sec <= 0 || catalog.gripper_.force < 20 ||
    catalog.gripper_.force > 100 || catalog.gripper_.velocity < 0 ||
    catalog.gripper_.velocity > 100 || catalog.gripper_.service_timeout_sec <= 0 ||
    catalog.gripper_.feedback_timeout_sec <= 0 || catalog.gripper_.contact_stable_sec <= 0)
  {
    throw std::invalid_argument("invalid arm or gripper workflow setting");
  }

  for (const auto &item : root["poses"]) {
    const std::string name = item.first.as<std::string>();
    catalog.poses_.emplace(name, parse_joints(item.second, name));
  }
  for (const auto &item : root["controls"]) {
    const std::string name = item.first.as<std::string>();
    const YAML::Node node = item.second;
    ControlDefinition control;
    control.name = name;
    control.type = text(node, "type");
    control.preop = text(node, "preop");
    control.up = text(node, "up");
    control.down = text(node, "down");
    control.mid = text(node, "mid");
    control.up_settle = text(node, "up_settle");
    control.up_lift = text(node, "up_lift");
    control.down_settle = text(node, "down_settle");
    control.down_lift = text(node, "down_lift");
    control.pressed = text(node, "pressed");
    control.states = string_map(node, "states");
    control.state_exits = string_map(node, "state_exits");
    control.open_position = integer(node, "open_position", -1);
    control.hold_position = integer(node, "hold_position", -1);
    control.hold_min = integer(node, "hold_min", -1);
    control.hold_max = integer(node, "hold_max", -1);
    control.return_speed_percent = integer(node, "return_speed_percent", 0);
    control.allow_contact_stop = flag(node, "allow_contact_stop", false);
    if (control.type != "toggle" && control.type != "landing_gear" &&
      control.type != "button" && control.type != "knob")
    {
      throw std::invalid_argument("unsupported control type for " + name);
    }
    if (control.open_position < 0 || control.open_position > 1000 ||
      control.hold_position < 0 || control.hold_position > 1000 ||
      control.hold_min < 0 || control.hold_max > 1000 ||
      control.hold_min > control.hold_position ||
      control.hold_position > control.hold_max || control.return_speed_percent < 0 ||
      control.return_speed_percent > 100)
    {
      throw std::invalid_argument("invalid gripper positions for " + name);
    }
    auto require_pose = [&](const std::string &pose_name) {
        if (pose_name.empty() || catalog.poses_.count(pose_name) == 0) {
          throw std::invalid_argument("control " + name + " references missing pose " + pose_name);
        }
      };
    require_pose(control.preop);
    if (control.type == "toggle") {
      require_pose(control.up);
      require_pose(control.down);
      if (!control.mid.empty()) require_pose(control.mid);
    } else if (control.type == "landing_gear") {
      require_pose(control.up_settle);
      require_pose(control.up_lift);
      require_pose(control.down_settle);
      require_pose(control.down_lift);
    } else if (control.type == "button") {
      require_pose(control.pressed);
      if (control.mid.empty()) throw std::invalid_argument("button " + name + " requires mid pose");
      require_pose(control.mid);
    } else {
      if (control.states.empty()) throw std::invalid_argument("knob " + name + " has no states");
      for (const auto &state : control.states) require_pose(state.second);
      if (!control.mid.empty()) require_pose(control.mid);
      for (const auto &state_exit : control.state_exits) {
        if (control.states.count(state_exit.first) == 0) {
          throw std::invalid_argument("knob " + name + " has exit pose for unknown state");
        }
        require_pose(state_exit.second);
      }
    }
    catalog.controls_.emplace(name, control);
  }
  return catalog;
}

std::array<double, 7> ControlCatalog::pose(const std::string &name) const
{
  const auto found = poses_.find(name);
  if (found == poses_.end()) throw std::invalid_argument("unknown pose: " + name);
  return found->second;
}

const ControlDefinition &ControlCatalog::control(const std::string &name) const
{
  const auto found = controls_.find(name);
  if (found == controls_.end()) throw std::invalid_argument("control is not configured: " + name);
  return found->second;
}

WorkflowPlan ControlCatalog::build_plan(
  const std::string &requested_control, const std::string &requested_current,
  const std::string &requested_target) const
{
  const std::string control_name = normalize_control_name(requested_control);
  const ControlDefinition &definition = control(control_name);
  const std::string current = lower(requested_current);
  const std::string target = lower(requested_target);
  WorkflowPlan plan{control_name, current, target, {}};
  auto move = [&](const std::string &name, const std::string &pose_name,
      bool trajectory_connect = false, int speed_percent = 0) {
      PlannedStep step;
      step.action = StepAction::MOVE_ARM;
      step.name = name;
      step.pose_name = pose_name;
      step.joints_rad = pose(pose_name);
      step.trajectory_connect = trajectory_connect;
      step.speed_percent = speed_percent;
      plan.steps.push_back(step);
    };
  auto gripper = [&](StepAction action, const std::string &name,
      int target_value, int low, int high, bool allow_contact)
    {
      PlannedStep step;
      step.action = action;
      step.name = name;
      step.gripper_target = target_value;
      step.gripper_min = low;
      step.gripper_max = high;
      step.allow_contact_stop = allow_contact;
      plan.steps.push_back(step);
    };

  auto state_pose_name = [&](const std::string &state) -> std::string {
      const auto found = definition.states.find(state);
      if (found == definition.states.end()) {
        throw std::invalid_argument("unknown state '" + state + "' for " + control_name);
      }
      return found->second;
    };
  auto state_exit_name = [&](const std::string &state) -> std::string {
      const auto found = definition.state_exits.find(state);
      return found == definition.state_exits.end() ? "" : found->second;
    };
  auto open_gripper = [&](const std::string &name) {
      gripper(
        StepAction::OPEN_GRIPPER, name, definition.open_position,
        std::max(0, definition.open_position - 5),
        std::min(1000, definition.open_position + 5), false);
    };
  auto hold_gripper = [&](const std::string &name) {
      gripper(
        StepAction::HOLD_GRIPPER, name, definition.hold_position,
        definition.hold_min, definition.hold_max, definition.allow_contact_stop);
    };

  if (definition.type == "button") {
    const bool valid_current = current == "preop" || current == "released";
    const bool valid_target = target == "pressed" || target == "on";
    if (!valid_current || !valid_target) {
      throw std::invalid_argument("button expects current_state=preop/released and target_state=pressed/on");
    }
    plan.current_state = "preop";
    plan.target_state = "pressed";
    move("move_to_preop", definition.preop);
    hold_gripper("close_for_press");
    move("move_to_mid", definition.mid, true);
    move("move_to_pressed", definition.pressed);
    move("return_to_mid", definition.mid, true);
    move("return_to_preop", definition.preop);
    open_gripper("release_after_press");
    return plan;
  }

  if (definition.type == "knob") {
    const bool current_is_preop = current == "preop";
    const bool target_is_preop = target == "preop";
    const bool current_is_state = definition.states.count(current) != 0;
    const bool target_is_state = definition.states.count(target) != 0;
    const int return_speed = definition.return_speed_percent;

    if (current_is_preop && target_is_state) {
      move("move_to_preop", definition.preop);
      const std::string target_pose = state_pose_name(target);
      const std::string target_exit = state_exit_name(target);
      if (!target_exit.empty()) move("move_to_state_exit", target_exit, true);
      move("enter_state_" + target, target_pose);
      hold_gripper("hold_gripper");
      return plan;
    }
    if (current_is_state && target_is_preop) {
      open_gripper("open_gripper_at_state");
      const std::string exit_pose = state_exit_name(current);
      if (!exit_pose.empty()) {
        move("move_to_state_exit", exit_pose, true);
        move("return_to_preop", definition.preop, false, return_speed);
      } else {
        move("return_to_preop", definition.preop);
      }
      return plan;
    }
    if (current_is_state && target_is_state) {
      if (current == target) throw std::invalid_argument("knob source and target states must differ");
      hold_gripper("hold_gripper_before_rotate");
      if ((current == "0" && target == "90") || (current == "90" && target == "0")) {
        move("rotate_via_mid", definition.mid, true);
      }
      move("rotate_to_" + target, state_pose_name(target));
      open_gripper("open_gripper_after_rotate");
      const std::string target_exit = state_exit_name(target);
      if (!target_exit.empty()) {
        move("move_to_state_exit", target_exit, true);
        move("return_to_preop", definition.preop, false, return_speed);
      } else {
        move("return_to_preop", definition.preop);
      }
      return plan;
    }
    throw std::invalid_argument("knob expects preop->state, state->preop, or state->state");
  }

  if ((current != "up" && current != "down") || (target != "up" && target != "down")) {
    throw std::invalid_argument("current_state and target_state must be up or down");
  }
  if (current == target) throw std::invalid_argument("current_state and target_state must differ");

  open_gripper("open_gripper");
  move("move_to_preop", definition.preop);

  if (definition.type == "landing_gear") {
    const std::string source_settle = current == "up" ?
      definition.up_settle : definition.down_settle;
    const std::string source_lift = current == "up" ?
      definition.up_lift : definition.down_lift;
    const std::string target_lift = target == "up" ?
      definition.up_lift : definition.down_lift;
    move("move_to_source_settle", source_settle);
    hold_gripper("hold_gripper");
    move("move_to_source_lift", source_lift);
    move("move_to_target_lift", target_lift);
  } else {
    move("move_to_source_" + current, state_pose(definition, current));
    hold_gripper("hold_gripper");
    if (!definition.mid.empty()) move("move_to_mid", definition.mid);
    move("move_to_target_" + target, state_pose(definition, target));
  }

  open_gripper("exit_open_gripper");
  move("exit_to_preop", definition.preop);
  return plan;
}

}  // namespace rm_panel_control
