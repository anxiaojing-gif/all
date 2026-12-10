#include <functional>
#include <memory>
#include <stdexcept>
#include <string>

#include <rclcpp/rclcpp.hpp>
#include <std_msgs/msg/int32.hpp>
#include <std_srvs/srv/trigger.hpp>

#include "rm_driver/dm_gripper.hpp"
#include "rm_driver/srv/hand_control.hpp"
#include "rm_driver/srv/set_value.hpp"

using HandControl = rm_driver::srv::HandControl;
using SetValue = rm_driver::srv::SetValue;
using Trigger = std_srvs::srv::Trigger;

class DmGripperControlNode : public rclcpp::Node
{
public:
    DmGripperControlNode() : Node("dm_gripper_control_service", "left")
    {
        arm_ip_ = declare_parameter<std::string>("arm_ip", "21.125.253.128");
        tcp_port_ = declare_parameter<int>("tcp_port", 8080);
        const int device_id = declare_parameter<int>("device_id", 1);
        const bool auto_init = declare_parameter<bool>("auto_init", true);
        open_position_ = declare_parameter<int>("open_position", 1000);
        close_position_ = declare_parameter<int>("close_position", 0);
        if (arm_ip_.empty() || tcp_port_ < 1 || tcp_port_ > 65535 ||
            device_id < 1 || device_id > 247 ||
            open_position_ < 0 || open_position_ > 1000 ||
            close_position_ < 0 || close_position_ > 1000) {
            throw std::invalid_argument("Invalid DM gripper address, device_id or position parameter");
        }
        gripper_ = std::make_unique<DmGripper>(device_id);
        control_srv_ = create_service<HandControl>("control_dm_gripper",
            [this](const std::shared_ptr<HandControl::Request> req,
                   std::shared_ptr<HandControl::Response> resp) {
                if (req->action == "open") resp->success = gripper_->set_position(open_position_);
                else if (req->action == "close") resp->success = gripper_->set_position(close_position_);
                else if (req->action == "init") resp->success = initialize();
                else if (req->action == "stop") resp->success = gripper_->stop();
                else {
                    resp->success = false;
                    resp->message = "Unsupported action. Use open, close, init or stop.";
                    return;
                }
                resp->message = resp->success
                    ? req->action + " command accepted."
                    : req->action + " failed; check connection, Modbus and initialization.";
            });
        init_srv_ = create_service<Trigger>("dm_gripper/init",
            [this](const std::shared_ptr<Trigger::Request>, std::shared_ptr<Trigger::Response> resp) {
                resp->success = initialize();
                resp->message = resp->success ? "Initialized." : "Initialization failed.";
            });
        stop_srv_ = create_service<Trigger>("dm_gripper/stop",
            [this](const std::shared_ptr<Trigger::Request>, std::shared_ptr<Trigger::Response> resp) {
                resp->success = gripper_->stop();
                resp->message = resp->success ? "Stop command accepted." : "Stop failed.";
            });
        position_srv_ = value_service("dm_gripper/set_position", &DmGripper::set_position);
        force_srv_ = value_service("dm_gripper/set_force", &DmGripper::set_force);
        velocity_srv_ = value_service("dm_gripper/set_velocity", &DmGripper::set_velocity);
        position_pub_ = create_publisher<std_msgs::msg::Int32>("dm_gripper/position", 10);
        state_pub_ = create_publisher<std_msgs::msg::Int32>("dm_gripper/state", 10);
        // Default callback group serializes polling and commands on this connection.
        timer_ = create_wall_timer(std::chrono::milliseconds(200), [this]() {
            int value;
            if (gripper_->read_position(value)) {
                std_msgs::msg::Int32 msg;
                msg.data = value;
                position_pub_->publish(msg);
            }
            if (gripper_->read_state(value)) {
                std_msgs::msg::Int32 msg;
                msg.data = value;
                state_pub_->publish(msg);
            }
        });
        const bool connected = gripper_->connect(arm_ip_, tcp_port_);
        if (!connected) {
            RCLCPP_ERROR(get_logger(), "Cannot connect DM gripper at %s:%d; retry with init service.",
                         arm_ip_.c_str(), tcp_port_);
        } else if (auto_init && !initialize()) {
            RCLCPP_ERROR(get_logger(), "DM gripper initialization or default force setup failed.");
        }
        RCLCPP_INFO(get_logger(), "DM gripper service: %s", control_srv_->get_service_name());
    }

private:
    bool initialize()
    {
        return gripper_->connect(arm_ip_, tcp_port_) &&
               gripper_->initialize() && gripper_->set_force(40);
    }

    rclcpp::Service<SetValue>::SharedPtr value_service(
        const std::string &name, bool (DmGripper::*setter)(int))
    {
        return create_service<SetValue>(name,
            [this, setter](const std::shared_ptr<SetValue::Request> req,
                           std::shared_ptr<SetValue::Response> resp) {
                resp->success = ((*gripper_).*setter)(req->value);
            });
    }

    std::string arm_ip_;
    int tcp_port_;
    int open_position_, close_position_;
    std::unique_ptr<DmGripper> gripper_;
    rclcpp::Service<HandControl>::SharedPtr control_srv_;
    rclcpp::Service<Trigger>::SharedPtr init_srv_, stop_srv_;
    rclcpp::Service<SetValue>::SharedPtr position_srv_, force_srv_, velocity_srv_;
    rclcpp::Publisher<std_msgs::msg::Int32>::SharedPtr position_pub_, state_pub_;
    rclcpp::TimerBase::SharedPtr timer_;
};

int main(int argc, char **argv)
{
    rclcpp::init(argc, argv);
    rclcpp::spin(std::make_shared<DmGripperControlNode>());
    rclcpp::shutdown();
    return 0;
}
