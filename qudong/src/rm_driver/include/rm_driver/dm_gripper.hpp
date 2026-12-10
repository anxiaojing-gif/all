#pragma once

#include <chrono>
#include <functional>
#include <string>
#include <thread>

#include "rm_interface.h"

// The AG95 protocol and ranges are preserved from rm_dm_gripper.
class DmGripper
{
public:
    using Sleep = std::function<void(int)>;
    explicit DmGripper(int device_id, Sleep sleep = [](int ms) {
        std::this_thread::sleep_for(std::chrono::milliseconds(ms));
    }) : device_id_(device_id), sleep_(sleep) {}

    ~DmGripper() { disconnect(); }
    DmGripper(const DmGripper &) = delete;
    DmGripper &operator=(const DmGripper &) = delete;

    bool connect(const std::string &ip, int port)
    {
        if (ready_) return true;
        disconnect();
        // The gripper only needs TCP/Modbus. Triple mode would bind the arm's UDP port again.
        if (rm_init(RM_DUAL_MODE_E) != 0) return false;
        sdk_initialized_ = true;
        handle_ = rm_create_robot_arm(ip.c_str(), port);
        if (!handle_ || handle_->id < 0) {
            handle_ = nullptr;
            disconnect();
            return false;
        }
        if (rm_set_modbus_mode(handle_, 1, 115200, 5) != 0) {
            disconnect();
            return false;
        }
        ready_ = true;
        return true;
    }

    bool initialize()
    {
        if (!write(0x0100, 165)) return false;
        for (int i = 0; i < 60; ++i) {
            sleep_(200);
            int state = -1;
            if (read(0x0200, state)) {
                if (state == 1) return true;
                if (state == 0 && !write(0x0100, 165)) return false;
            }
        }
        return false;
    }

    bool stop()
    {
        const bool stopped = write(0x0502, 1);
        sleep_(100);
        const bool reset = write(0x0502, 0);
        return stopped && reset;
    }

    bool set_position(int value) { return value >= 0 && value <= 1000 && write(0x0103, value); }
    bool set_force(int value) { return value >= 20 && value <= 100 && write(0x0101, value); }
    bool set_velocity(int value) { return value >= 0 && value <= 100 && write(0x0104, value); }
    bool read_position(int &value) { return read(0x0202, value); }
    bool read_state(int &value) { return read(0x0201, value); }

private:
    rm_peripheral_read_write_params_t params(int address) const
    {
        rm_peripheral_read_write_params_t p{};
        p.port = 1;
        p.device = device_id_;
        p.address = address;
        p.num = 1;
        return p;
    }

    bool write(int address, int value)
    {
        return ready_ && rm_write_single_register(handle_, params(address), value) == 0;
    }

    bool read(int address, int &value)
    {
        return ready_ && rm_read_holding_registers(handle_, params(address), &value) == 0;
    }

    void disconnect()
    {
        ready_ = false;
        if (handle_) rm_delete_robot_arm(handle_);
        handle_ = nullptr;
        if (sdk_initialized_) rm_destroy();
        sdk_initialized_ = false;
    }

    int device_id_;
    Sleep sleep_;
    rm_robot_handle *handle_ = nullptr;
    bool sdk_initialized_ = false;
    bool ready_ = false;
};
