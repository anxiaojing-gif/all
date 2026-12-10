#!/usr/bin/env bash
set -eo pipefail

workspace=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
source /opt/ros/humble/setup.bash
if [[ ! -f "$workspace/install/setup.bash" ]]; then
  echo "Build the workspace first: cd $workspace && ./build.sh" >&2
  exit 1
fi
source "$workspace/install/setup.bash"

exec ros2 launch rm_panel_control panel_control.launch.py
