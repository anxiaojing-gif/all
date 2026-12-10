// Hardware-free SDK substitute for verifying the preserved hand register protocol.
#include "rm_interface.h"

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <unistd.h>

namespace {
bool fail(const char *stage)
{
    const char *configured = std::getenv("PA2_TEST_FAILURE");
    return configured && std::strcmp(configured, stage) == 0;
}
}

extern "C" {
void rm_set_log_call_back(void (*)(const char *, va_list), int) {}
int rm_init(rm_thread_mode_e) { return fail("init") ? -1 : 0; }
int rm_destroy() { std::puts("destroy"); return 0; }
rm_robot_handle *rm_create_robot_arm(const char *ip, int port)
{
    std::printf("connect %s %d\n", ip, port);
    static rm_robot_handle handle{1};
    handle.id = fail("invalid_handle") ? -1 : 1;
    return fail("connect") ? nullptr : &handle;
}
int rm_delete_robot_arm(rm_robot_handle *)
{
    std::puts("disconnect");
    return 0;
}
int rm_set_modbus_mode(rm_robot_handle *, int port, int baudrate, int timeout)
{
    std::printf("modbus %d %d %d\n", port, baudrate, timeout);
    return fail("modbus") ? -1 : 0;
}
int rm_write_single_register(rm_robot_handle *, rm_peripheral_read_write_params_t p, int value)
{
    std::printf("write %d %d %04X %d\n", p.port, p.device, p.address, value);
    return fail("write") ? -1 : 0;
}
int usleep(useconds_t microseconds)
{
    std::printf("usleep %u\n", microseconds);
    return 0;
}
unsigned int sleep(unsigned int seconds)
{
    std::printf("sleep %u\n", seconds);
    return 0;
}
}
