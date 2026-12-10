#!/usr/bin/env bash
set -eo pipefail

workspace=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
source "$workspace/ros-env.bash"

exec ros2 launch "$workspace/src/rm_driver/launch/rm_driver.launch.py" "$@"
