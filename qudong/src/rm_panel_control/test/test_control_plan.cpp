#include <cassert>
#include <iostream>
#include <stdexcept>
#include <string>

#include "rm_panel_control/control_plan.hpp"

int main(int argc, char **argv)
{
  assert(argc == 2);
  const auto catalog = rm_panel_control::ControlCatalog::load(argv[1]);
  assert(catalog.gripper().position_service == "/left/dm_gripper/set_position");
  assert(catalog.gripper().position_topic == "/left/dm_gripper/position");

  const auto toggle = catalog.build_plan("toggle1", "up", "down");
  assert(toggle.steps.size() == 7);
  assert(toggle.steps[0].action == rm_panel_control::StepAction::OPEN_GRIPPER);
  assert(toggle.steps[1].pose_name == "toggle_123_pre_op");
  assert(toggle.steps[2].pose_name == "toggle_1_up_op");
  assert(toggle.steps[4].pose_name == "toggle_1_down_op");
  assert(toggle.steps[5].name == "exit_open_gripper");
  assert(toggle.steps[6].name == "exit_to_preop");
  assert(toggle.steps[6].pose_name == "toggle_123_pre_op");

  const auto flap = catalog.build_plan("FLAP", "up", "down");
  assert(flap.steps.size() == 8);
  assert(flap.steps[4].pose_name == "flap_mid_op");
  assert(flap.steps[5].pose_name == "flap_down_op");

  const auto landing = catalog.build_plan("landing_gear", "up", "down");
  assert(landing.steps.size() == 8);
  assert(landing.steps[2].pose_name == "landing_gear_up_settle_op");
  assert(landing.steps[4].pose_name == "landing_gear_up_lift_op");
  assert(landing.steps[5].pose_name == "landing_gear_down_lift_op");
  assert(landing.steps[6].name == "exit_open_gripper");
  assert(landing.steps[7].name == "exit_to_preop");

  const auto button = catalog.build_plan("jett_bottom", "preop", "pressed");
  assert(button.steps.size() == 7);
  assert(button.steps[0].pose_name == "left_panel_2_pre_op");
  assert(button.steps[1].gripper_target == 0);
  assert(button.steps[2].pose_name == "jett_bottom_mid");
  assert(button.steps[2].trajectory_connect);
  assert(button.steps[3].pose_name == "jett_bottom_on");
  assert(button.steps[4].trajectory_connect);
  assert(button.steps[5].pose_name == "left_panel_2_pre_op");
  assert(button.steps[6].gripper_target == 200);

  const auto knob_enter = catalog.build_plan("emerge_park", "preop", "90");
  assert(knob_enter.steps.size() == 4);
  assert(knob_enter.steps[0].pose_name == "emerge_park_pre_op");
  assert(knob_enter.steps[1].pose_name == "emerge_park_90_exit");
  assert(knob_enter.steps[1].trajectory_connect);
  assert(knob_enter.steps[2].pose_name == "emerge_park_90");
  assert(knob_enter.steps[3].gripper_target == 100);

  const auto knob_exit = catalog.build_plan("emerge_park", "90", "preop");
  assert(knob_exit.steps.size() == 3);
  assert(knob_exit.steps[0].gripper_target == 200);
  assert(knob_exit.steps[1].pose_name == "emerge_park_90_exit");
  assert(knob_exit.steps[1].trajectory_connect);
  assert(knob_exit.steps[2].pose_name == "emerge_park_pre_op");
  assert(knob_exit.steps[2].speed_percent == 20);

  const auto knob_rotate = catalog.build_plan("emerge_park", "0", "90");
  assert(knob_rotate.steps.size() == 6);
  assert(knob_rotate.steps[0].gripper_target == 100);
  assert(knob_rotate.steps[1].pose_name == "emerge_park_mid");
  assert(knob_rotate.steps[1].trajectory_connect);
  assert(knob_rotate.steps[2].pose_name == "emerge_park_90");
  assert(knob_rotate.steps[5].speed_percent == 20);

  assert(rm_panel_control::normalize_control_name("toggle_1") == "toggle1");
  assert(rm_panel_control::normalize_control_name("toogle3") == "toggle3");
  assert(rm_panel_control::normalize_control_name("launchbar") == "launch_bar");
  assert(rm_panel_control::normalize_control_name("jett") == "jett_bottom");
  assert(rm_panel_control::normalize_control_name("emerge") == "emerge_park");

  bool same_state_rejected = false;
  try {
    catalog.build_plan("toggle1", "up", "up");
  } catch (const std::invalid_argument &) {
    same_state_rejected = true;
  }
  assert(same_state_rejected);

  bool missing_rejected = false;
  try {
    catalog.build_plan("toggle9", "up", "down");
  } catch (const std::invalid_argument &) {
    missing_rejected = true;
  }
  assert(missing_rejected);

  std::cout << "panel control plan tests passed\n";
  return 0;
}
