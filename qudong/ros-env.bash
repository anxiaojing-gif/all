# 供驱动、上位机和 ROS 2 命令行加载同一套消息与通信配置。
rx75_driver_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) || return 1
rx75_driver_setup="$rx75_driver_dir/install/local_setup.bash"
if [[ -r "$rx75_driver_dir/install/site/local_setup.bash" ]]; then
    rx75_driver_setup="$rx75_driver_dir/install/site/local_setup.bash"
fi
if [[ ! -r /opt/ros/humble/setup.bash || ! -r "$rx75_driver_setup" ]]; then
    printf '需要 ROS 2 Humble 和 qudong 的安装产物。请在 %s 执行 bash build.sh。\n' "$rx75_driver_dir" >&2
    return 1
fi
source /opt/ros/humble/setup.bash || return 1
source "$rx75_driver_setup" || return 1
export ROS_DOMAIN_ID=${ROS_DOMAIN_ID:-76}
if [[ ! -r ${FASTRTPS_DEFAULT_PROFILES_FILE:-} && ! -r ${FASTDDS_DEFAULT_PROFILES_FILE:-} ]]; then
    export FASTRTPS_DEFAULT_PROFILES_FILE="$rx75_driver_dir/fastdds-shm.xml"
    export ROS_LOCALHOST_ONLY=0
fi
unset rx75_driver_dir rx75_driver_setup
