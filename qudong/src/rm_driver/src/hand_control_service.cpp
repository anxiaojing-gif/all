// Preserve the reference service's per-request hand_tool subprocess model.
#include <rclcpp/rclcpp.hpp>

#include <cerrno>
#include <cstring>
#include <functional>
#include <memory>
#include <spawn.h>
#include <stdexcept>
#include <string>
#include <sys/wait.h>

#include "rm_driver/srv/hand_control.hpp"

extern char **environ;
using HandControl = rm_driver::srv::HandControl;

class HandControlNode : public rclcpp::Node
{
public:
    HandControlNode() : Node("hand_control_service")
    {
        tool_path_ = declare_parameter<std::string>("tool_path", "");
        arm_ip_ = declare_parameter<std::string>("arm_ip", "21.125.253.129");
        const int tcp_port = declare_parameter<int>("tcp_port", 8080);
        if (tcp_port < 1 || tcp_port > 65535 || arm_ip_.empty()) {
            throw std::invalid_argument("Invalid hand arm_ip or tcp_port parameter");
        }
        tcp_port_ = std::to_string(tcp_port);
        service_ = create_service<HandControl>(
            "control_hand",
            std::bind(&HandControlNode::handle_request, this,
                      std::placeholders::_1, std::placeholders::_2));
        RCLCPP_INFO(get_logger(), "Hand control service ready for %s:%s.",
                    arm_ip_.c_str(), tcp_port_.c_str());
    }

private:
    void handle_request(const std::shared_ptr<HandControl::Request> request,
                        std::shared_ptr<HandControl::Response> response)
    {
        response->success = false;
        if (request->action != "open" && request->action != "close" &&request->action != "shoot" ) {
            response->message = "Unsupported action. Use open/close/shoot .";
            return;
        }
        if (tool_path_.empty()) {
            response->message = "tool_path must point to the installed hand_tool directory.";
            return;
        }
        const std::string executable = tool_path_ + "/hand_tool";
        // Pass arguments directly so paths and requests never go through a shell.
        char *args[] = {
            const_cast<char *>(executable.c_str()),
            const_cast<char *>(request->action.c_str()),
            const_cast<char *>(arm_ip_.c_str()),
            const_cast<char *>(tcp_port_.c_str()),
            nullptr,
        };
        pid_t child;
        const int spawn_error = posix_spawn(
            &child, executable.c_str(), nullptr, nullptr, args, environ);
        if (spawn_error != 0) {
            response->message = std::string("Cannot start hand_tool: ") +
                                std::strerror(spawn_error);
            RCLCPP_ERROR(get_logger(), "%s", response->message.c_str());
            return;
        }
        int status = 0;
        pid_t result;
        do {
            result = waitpid(child, &status, 0);
        } while (result == -1 && errno == EINTR);
        if (result == -1) {
            response->message = std::string("Cannot wait for hand_tool: ") +
                                std::strerror(errno);
        } else if (WIFEXITED(status) && WEXITSTATUS(status) == 0) {
            response->success = true;
            response->message = "Action completed by subprocess.";
        } else if (WIFEXITED(status)) {
            response->message = "Subprocess failed with code: " +
                                std::to_string(WEXITSTATUS(status));
        } else {
            response->message = "Hand tool terminated abnormally.";
        }
        if (!response->success) {
            RCLCPP_ERROR(get_logger(), "%s", response->message.c_str());
        }
    }

    std::string tool_path_;
    std::string arm_ip_;
    std::string tcp_port_;
    rclcpp::Service<HandControl>::SharedPtr service_;
};

int main(int argc, char **argv)
{
    rclcpp::init(argc, argv);
    rclcpp::spin(std::make_shared<HandControlNode>());
    rclcpp::shutdown();
    return 0;
}
