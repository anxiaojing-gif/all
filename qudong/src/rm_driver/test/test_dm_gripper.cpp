// Exercise the actual protocol implementation without ROS, network or hardware.
#include "rm_driver/dm_gripper.hpp"

#include <iostream>
#include <stdexcept>
#include <utility>
#include <vector>

namespace {
std::vector<std::pair<int, int>> writes;
std::vector<int> reads, delays;
int failure = 0;
int init_state = 1;
int deletes = 0, destroys = 0, connections = 0;
void check(bool ok) { if (!ok) throw std::runtime_error("DM gripper regression failed"); }
void reset()
{
    writes.clear(); reads.clear(); delays.clear();
    failure = 0; init_state = 1; deletes = destroys = connections = 0;
}
DmGripper::Sleep no_wait = [](int ms) { delays.push_back(ms); };
}

extern "C" {
int rm_init(rm_thread_mode_e mode)
{
    check(mode == RM_DUAL_MODE_E);
    return failure == 1 ? -1 : 0;
}
int rm_destroy() { ++destroys; return 0; }
rm_robot_handle *rm_create_robot_arm(const char *ip, int port)
{
    check(std::string(ip) == "192.0.2.10" && port == 8080);
    ++connections;
    static rm_robot_handle handle{1};
    handle.id = failure == 3 ? -1 : 1;
    return failure == 2 ? nullptr : &handle;
}
int rm_delete_robot_arm(rm_robot_handle *) { ++deletes; return 0; }
int rm_set_modbus_mode(rm_robot_handle *, int port, int baud, int timeout)
{
    check(port == 1 && baud == 115200 && timeout == 5);
    return failure == 4 ? -1 : 0;
}
int rm_write_single_register(rm_robot_handle *, rm_peripheral_read_write_params_t p, int value)
{
    check(p.port == 1 && p.device == 7 && p.num == 1);
    writes.emplace_back(p.address, value);
    return failure == 5 ? -1 : 0;
}
int rm_read_holding_registers(rm_robot_handle *, rm_peripheral_read_write_params_t p, int *value)
{
    check(p.port == 1 && p.device == 7 && p.num == 1);
    reads.push_back(p.address);
    *value = p.address == 0x0200 ? init_state : (p.address == 0x0202 ? 750 : 2);
    return failure == 6 ? -1 : 0;
}
}

int main()
{
    reset();
    {
        DmGripper gripper(7, no_wait);
        check(!gripper.set_position(100));
        check(writes.empty());
        check(gripper.connect("192.0.2.10", 8080));
        check(gripper.initialize());
        check(writes == std::vector<std::pair<int, int>>{{0x0100, 165}});
        check(reads == std::vector<int>{0x0200});
        check(delays == std::vector<int>{200});
        check(gripper.set_position(1000) && gripper.set_position(0));
        check(gripper.set_force(20) && gripper.set_force(100));
        check(gripper.set_velocity(0) && gripper.set_velocity(100));
        const auto count = writes.size();
        check(!gripper.set_position(-1) && !gripper.set_position(1001));
        check(!gripper.set_force(19) && !gripper.set_force(101));
        check(!gripper.set_velocity(-1) && !gripper.set_velocity(101));
        check(writes.size() == count);
        check(writes == std::vector<std::pair<int, int>>{
            {0x0100, 165}, {0x0103, 1000}, {0x0103, 0},
            {0x0101, 20}, {0x0101, 100}, {0x0104, 0}, {0x0104, 100}});
        int position = -1, state = -1;
        check(gripper.read_position(position) && position == 750);
        check(gripper.read_state(state) && state == 2);
        check(gripper.stop());
        check(writes[writes.size() - 2] == std::make_pair(0x0502, 1));
        check(writes.back() == std::make_pair(0x0502, 0));
        check(delays.back() == 100);
        failure = 5;
        check(!gripper.set_position(500));
        check(!gripper.stop());
        check(writes.back() == std::make_pair(0x0502, 0));
        failure = 6;
        check(!gripper.read_position(position));
    }
    check(deletes == 1 && destroys == 1);

    for (int stage = 1; stage <= 4; ++stage) {
        reset();
        {
            DmGripper gripper(7, no_wait);
            failure = stage;
            check(!gripper.connect("192.0.2.10", 8080));
            check(!gripper.set_position(500));
            check(writes.empty());
            failure = 0;
            check(gripper.connect("192.0.2.10", 8080));
            check(gripper.set_position(500));
        }
        check(deletes == (stage == 4 ? 2 : 1));
        check(destroys == (stage == 1 ? 1 : 2));
    }
    for (int state : {0, 2}) {
        reset();
        DmGripper gripper(7, no_wait);
        check(gripper.connect("192.0.2.10", 8080));
        init_state = state;
        check(!gripper.initialize());
        check(reads.size() == 60 && delays.size() == 60);
        check(writes.size() == (state == 0 ? 61u : 1u));
    }
    reset();
    {
        DmGripper gripper(7, no_wait);
        check(gripper.connect("192.0.2.10", 8080));
        failure = 6;
        check(!gripper.initialize());
        check(reads.size() == 60);
    }
    std::cout << "DM gripper protocol checks passed\n";
}
