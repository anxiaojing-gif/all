#!/usr/bin/env bash

rx75_run_arms() {
    local workspace
    workspace=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) || return 1
    source "$workspace/ros-env.bash" || return 1

    set -- launch "$workspace/src/rm_driver/launch/rm_driver.launch.py" "$@"
    if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
        exec ros2 "$@"
    fi
    # 由当前 Bash 加载环境，让驱动运行时仍可在这里执行 ros2 命令。
    ros2 "$@" &
}

if rx75_run_arms "$@"; then
    unset -f rx75_run_arms
else
    unset -f rx75_run_arms
    return 1 2>/dev/null || exit 1
fi
