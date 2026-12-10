// Preserve open/close behavior; test supports explicit per-finger register writes.
#include "rm_interface.h"

#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <array>
#include <string>
#include <unistd.h>

namespace {
struct Finger {
    const char *option;
    int address;
};

// 按手指排序：小拇指、无名指、中指、食指、拇指1、拇指2。
const std::array<Finger, 6> fingers{{
    {"--little", 0x0410},  // 小拇指
    {"--ring",   0x0411},  // 无名指
    {"--middle", 0x0412},  // 中指
    {"--index",  0x0413},  // 食指
    {"--thumb1", 0x0414},  // 拇指1
    {"--thumb2", 0x0415},  // 拇指2
}};

bool parse_register_value(const char *text, int &value)
{
    char *end = nullptr;
    errno = 0;
    const long parsed = std::strtol(text, &end, 10);
    if (errno != 0 || end == text || *end != '\0' || parsed < 0 || parsed > 65535) {
        return false;
    }
    value = static_cast<int>(parsed);
    return true;
}
}

bool write_reg(rm_robot_handle *handle, int addr, int data)
{
    rm_peripheral_read_write_params_t params{};
    params.port = 1;
    params.device = 1;
    params.address = addr;
    const int ret = rm_write_single_register(handle, params, data);
    if (ret != 0) {
        std::fprintf(stderr, "Write 0x%X failed: %d\n", addr, ret);
    }
    return ret == 0;
}

int main(int argc, char **argv)
{
    if (argc < 4) {
        std::fprintf(stderr, "Usage: hand_tool [open|close|test] ARM_IP TCP_PORT [-i LITTLE RING MIDDLE INDEX THUMB1 THUMB2 | --little V --ring V --middle V --index V --thumb1 V --thumb2 V]\n");
        return 1;
    }
    const std::string action = argv[1];
    if (action != "open" && action != "close" && action != "test" && action !="shoot") {
        std::fprintf(stderr, "Unsupported action: %s\n", action.c_str());
        return 1;
    }
    std::array<int, 6> test_values{};
    std::array<bool, 6> selected{};
    if (action == "test") {
        if (argc == 4) {
            // 最新参考程序只写拇指1；其余手指不发送命令。
            selected[4] = true;
            test_values[4] = 1720;
        } else if (std::string(argv[4]) == "-i") {
            if (argc != 11) {
                std::fprintf(stderr, "-i requires six values: LITTLE RING MIDDLE INDEX THUMB1 THUMB2.\n");
                return 1;
            }
            for (size_t i = 0; i < fingers.size(); ++i) {
                if (!parse_register_value(argv[5 + i], test_values[i])) {
                    std::fprintf(stderr, "Invalid register value: %s (expected 0..65535).\n", argv[5 + i]);
                    return 1;
                }
                selected[i] = true;
            }
        } else {
            for (int arg = 4; arg < argc; arg += 2) {
                size_t i = 0;
                while (i < fingers.size() && std::string(argv[arg]) != fingers[i].option) {
                    ++i;
                }
                if (i == fingers.size() || arg + 1 >= argc) {
                    std::fprintf(stderr, "Unknown finger or missing value: %s\n", argv[arg]);
                    return 1;
                }
                if (selected[i]) {
                    std::fprintf(stderr, "Duplicate finger: %s\n", argv[arg]);
                    return 1;
                }
                if (!parse_register_value(argv[arg + 1], test_values[i])) {
                    std::fprintf(stderr, "Invalid register value: %s (expected 0..65535).\n", argv[arg + 1]);
                    return 1;
                }
                selected[i] = true;
            }
        }
    } else if (argc != 4) {
        std::fprintf(stderr, "Finger parameters are only supported with the test action.\n");
        return 1;
    }
    char *port_end = nullptr;
    errno = 0;
    const long port = std::strtol(argv[3], &port_end, 10);
    if (errno != 0 || port_end == argv[3] || *port_end != '\0' ||
        port < 1 || port > 65535 || argv[2][0] == '\0') {
        std::fprintf(stderr, "Invalid arm IP or TCP port.\n");
        return 1;
    }

    rm_set_log_call_back(nullptr, 3);
    if (rm_init(RM_TRIPLE_MODE_E) != 0) {
        std::fprintf(stderr, "Failed to initialize RealMan SDK.\n");
        return 1;
    }
    rm_robot_handle *handle = rm_create_robot_arm(argv[2], static_cast<int>(port));
    if (!handle || handle->id < 0) {
        std::fprintf(stderr, "Failed to connect robot at %s:%ld.\n", argv[2], port);
        rm_destroy();
        return 1;
    }

    const int ret = rm_set_modbus_mode(handle, 1, 115200, action == "test" ? 50 : 500);
    if (ret != 0) {
        std::fprintf(stderr, "Set modbus failed: %d\n", ret);
        rm_delete_robot_arm(handle);
        rm_destroy();
        return 1;
    }
    if (action != "test") {
        usleep(100000);  // Preserve the original 100 ms mode-switch delay.
    }

    bool success;
    if (action == "test") {
        std::printf("Executing TEST...\n");
        success = true;
        bool index_written = false;
        bool waited = false;
        for (size_t i = 0; i < fingers.size(); ++i) {
            if (!selected[i]) {
                continue;
            }
            if (i >= 4 && index_written && !waited) {
                sleep(2);  // 原参考顺序：食指写入后，等待2秒再写拇指。
                waited = true;
            }
            std::printf("%s (0x%04X) = %d\n", fingers[i].option, fingers[i].address, test_values[i]);
            success = write_reg(handle, fingers[i].address, test_values[i]);
            if (!success) {
                break;
            }
            index_written = index_written || i == 3;
        }
    } else if (action == "close") {
        std::printf("Executing CLOSE...\n");
        success = write_reg(handle, 0x0410, 1100) && //little 
                  write_reg(handle, 0x0411, 1100) && //ring 
                  write_reg(handle, 0x0412, 1100) && //middle 
                  write_reg(handle, 0x0413, 1400); //index  
        if (success) {
            sleep(1);
            success =
                write_reg(handle, 0x0415, 1150)&& //thumb2
                write_reg(handle, 0x0414, 1250);  //thumb1 
                     
        }
    } else if(action == "shoot"){
        //扣扳机
        std::printf("Executing SHOOT...\n");
        success = write_reg(handle, 0x0413, 1100); //index
        if (success) {
            sleep(1);
            //释放
            success = write_reg(handle, 0x0413, 1400); //index
                     
        }
    }else {
        std::printf("Executing OPEN...\n");
        success = write_reg(handle, 0x0410, 1720) &&
                  write_reg(handle, 0x0411, 1720) &&
                  write_reg(handle, 0x0412, 1720) &&
                  write_reg(handle, 0x0413, 1720);
        if(success){
            sleep(1);
            success = write_reg(handle, 0x0415,  875) &&
                      write_reg(handle, 0x0414, 1400);
        }
                  
                  
    }

    // As in the reference tool, keep Modbus mode enabled between actions.
    rm_delete_robot_arm(handle);
    rm_destroy();
    return success ? 0 : 1;
}
