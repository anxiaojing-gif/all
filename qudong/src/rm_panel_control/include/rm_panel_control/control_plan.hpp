#pragma once

#include <array>
#include <string>
#include <unordered_map>
#include <vector>

namespace rm_panel_control
{

enum class StepAction
{
  MOVE_ARM,
  OPEN_GRIPPER,
  HOLD_GRIPPER,
};

struct PlannedStep
{
  StepAction action{};
  std::string name;
  std::string pose_name;
  std::array<double, 7> joints_rad{};
  int gripper_target = 0;
  int gripper_min = 0;
  int gripper_max = 0;
  bool allow_contact_stop = false;
  int speed_percent = 0;
  bool trajectory_connect = false;
};

struct WorkflowPlan
{
  std::string control_name;
  std::string current_state;
  std::string target_state;
  std::vector<PlannedStep> steps;
};

struct ArmSettings
{
  std::string movej_topic = "/left/rm_driver/movej_cmd";
  std::string movej_result_topic = "/left/rm_driver/movej_result";
  std::string stop_topic = "/left/rm_driver/move_stop_cmd";
  std::string stop_result_topic = "/left/rm_driver/move_stop_result";
  int speed_percent = 10;
  double move_timeout_sec = 90.0;
};

struct GripperSettings
{
  std::string position_service = "/left/dm_gripper/set_position";
  std::string force_service = "/left/dm_gripper/set_force";
  std::string velocity_service = "/left/dm_gripper/set_velocity";
  std::string position_topic = "/left/dm_gripper/position";
  int force = 20;
  int velocity = 20;
  double service_timeout_sec = 3.0;
  double feedback_timeout_sec = 15.0;
  double contact_stable_sec = 0.8;
};

struct ControlDefinition
{
  std::string name;
  std::string type;
  std::string preop;
  std::string up;
  std::string down;
  std::string mid;
  std::string up_settle;
  std::string up_lift;
  std::string down_settle;
  std::string down_lift;
  std::string pressed;
  std::unordered_map<std::string, std::string> states;
  std::unordered_map<std::string, std::string> state_exits;
  int open_position = 0;
  int hold_position = 0;
  int hold_min = 0;
  int hold_max = 0;
  int return_speed_percent = 0;
  bool allow_contact_stop = false;
};

class ControlCatalog
{
public:
  static ControlCatalog load(const std::string &path);

  WorkflowPlan build_plan(
    const std::string &control_name, const std::string &current_state,
    const std::string &target_state) const;

  const ArmSettings &arm() const {return arm_;}
  const GripperSettings &gripper() const {return gripper_;}

private:
  std::array<double, 7> pose(const std::string &name) const;
  const ControlDefinition &control(const std::string &name) const;

  ArmSettings arm_;
  GripperSettings gripper_;
  std::unordered_map<std::string, std::array<double, 7>> poses_;
  std::unordered_map<std::string, ControlDefinition> controls_;
};

std::string normalize_control_name(const std::string &value);

}  // namespace rm_panel_control
