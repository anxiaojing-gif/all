#include <iostream>
#include <sstream>
#include <string>
#include <vector>
#include <boost/asio.hpp>
#include <iomanip>
#include <thread> 
#include <map>
#include <cstdint>
#include <chrono>

using namespace std;
using namespace boost::asio;
using FingerDataMap = std::map<std::string, std::vector<uint16_t>>;
using PalmDataMap = std::map<std::string, uint16_t>;

// 寄存器字典
const struct {
    const char* name;
    int address;
} regdict[] = {
    {"mode", 1100},     // 手指控制模式（速度力保护，力闭环，阻抗，0-1-2）
    {"angleSet", 1040},
    {"forceSet", 1046},
    {"speedSet", 1052},
    {"angleAct", 1064},
    {"forceAct", 1070}
};

class SerialPort {
public:
    SerialPort(const string& port, unsigned int baudrate) : io(), serial(io, port) {
        serial.set_option(serial_port_base::baud_rate(baudrate));
        serial.set_option(serial_port_base::character_size(8)); // 数据位
        serial.set_option(serial_port_base::parity(serial_port_base::parity::none)); // 无校验位
        serial.set_option(serial_port_base::stop_bits(serial_port_base::stop_bits::one)); // 1个停止位
        cout << "串口 " << port << " 已打开" << endl;
    }

    void write(const vector<unsigned char>& data) {
        boost::asio::write(serial, buffer(data));
    }

    vector<unsigned char> read(size_t length) {
        vector<unsigned char> buffer(length);
        boost::asio::read(serial, boost::asio::buffer(buffer.data(), length));
        return buffer;  
    }
    
    
    size_t read_some(vector<unsigned char>& buffer) {
        return serial.read_some(boost::asio::buffer(buffer));
    }

    boost::asio::serial_port& getSerial() {
        return serial;
    }

private:
    io_context io;
    serial_port serial;
};

// 根据寄存器名称获取地址
int getAddressByName(const string& reg_name) {
    for (const auto& reg : regdict) {
        if (reg.name == reg_name) {
            return reg.address;  // 返回匹配的地址
        }
    }
    return -1;  // 未找到寄存器名称，返回 -1
}

// 写寄存器函数
void write_register(SerialPort& serial, int address_decimal, const string& id_value, const vector<int>& values_to_write) {
    if (values_to_write.size() > 6) {
        cerr << "超过允许的值数量，最多只能写入6个值！" << endl;
        return;
    }

    // 构建并发送数据
    vector<unsigned char> send_buffer;
    send_buffer.push_back(0xEB); 
    send_buffer.push_back(0x90);
    send_buffer.push_back(static_cast<unsigned char>(stoi(id_value)));  // 将 ID 转换为 unsigned char
    size_t num_values = values_to_write.size();
    unsigned char data_length = static_cast<unsigned char>(num_values * 2 + 3); 
    send_buffer.push_back(data_length);  
    send_buffer.push_back(0x12);  // 写寄存器命令
    send_buffer.push_back(static_cast<unsigned char>(address_decimal & 0xFF));  // 地址低八位
    send_buffer.push_back(static_cast<unsigned char>((address_decimal >> 8) & 0xFF));  // 地址高八位

    // 写入数据
    for (int value : values_to_write) {
        send_buffer.push_back(static_cast<unsigned char>(value & 0xFF));  // 写入值低八位
        send_buffer.push_back(static_cast<unsigned char>((value >> 8) & 0xFF));  // 写入值高八位
    }

    // 计算校验和，从 ID 部分开始
    unsigned char checksum = 0;
    for (size_t k = 2; k < send_buffer.size(); ++k) {
        checksum += send_buffer[k];
    }

    send_buffer.push_back(checksum & 0xFF);  // 添加校验和

    // 输出发送的数据
    cout << "发送的写入数据: ";
    for (auto byte : send_buffer) {
        cout << hex << setw(2) << setfill('0') << (int)byte << " ";
    }
    cout << endl;

    // 写入数据
    serial.write(send_buffer);

    // 读取并丢弃写入后的响应
    try {
        vector<unsigned char> discard_buffer = serial.read(9); 
        cout << "写操作后的响应数据已丢弃，字节数: " << discard_buffer.size() << endl;
    } catch (const std::exception& e) {
        cerr << "写操作后的响应数据读取失败: " << e.what() << endl;
    }
}

// 读寄存器函数
void read_register(SerialPort& serial, int address_decimal, const string& id_value, size_t length_to_read) {
    vector<int> parsed_values;

    // 构建并发送请求数据
    vector<unsigned char> send_buffer;
    send_buffer.push_back(0xEB); 
    send_buffer.push_back(0x90);
    send_buffer.push_back(static_cast<unsigned char>(stoi(id_value)));  // 将 ID 转换为 unsigned char
    send_buffer.push_back(0x04);
    send_buffer.push_back(0x11);
    send_buffer.push_back(static_cast<unsigned char>(address_decimal & 0xFF));  // 地址低八位
    send_buffer.push_back(static_cast<unsigned char>((address_decimal >> 8) & 0xFF));  // 地址高八位
    send_buffer.push_back(0x0C); // 读取寄存器长度

    // 计算校验和
    unsigned char checksum = 0;
    for (size_t k = 2; k < send_buffer.size(); ++k) {
        checksum += send_buffer[k];
    }

    send_buffer.push_back(checksum & 0xFF);

    cout << "发送的完整数据: ";
    for (auto byte : send_buffer) {
        cout << hex << setw(2) << setfill('0') << (int)byte << " ";
    }
    cout << endl;

    serial.write(send_buffer);  // 写入串口

    // 读取响应数据
    vector<unsigned char> received_data = serial.read(length_to_read);

    // 打印接收到的原始响应数据
    cout << "接收到的原始响应数据: ";
    for (auto byte : received_data) {
        cout << hex << setw(2) << setfill('0') << (int)byte << " ";
    }
    cout << endl;

    // 解析响应
    for (size_t j = 7; j < 19; j += 2) {
        if (j + 1 < received_data.size()) {
            int value = (received_data[j + 1] << 8) | received_data[j];
            if (value > 30000) {
                value -= 65535;
            }
            parsed_values.push_back(value);
        }
    }

    // 输出参数
    cout << "参数: ";
    for (int value : parsed_values) {
        cout << dec << value << " ";
    }
    cout << endl;
}

//读取触觉数据
std::pair<FingerDataMap, PalmDataMap> readTouchData(boost::asio::serial_port& serial) {

    uint8_t cmd[] = {0xEB, 0x90, 0x01, 0x04, 0x11, 0xB8, 0x0B, 0x44, 0x1D};
    boost::asio::write(serial, boost::asio::buffer(cmd, sizeof(cmd)));

    //  延时25ms
    std::this_thread::sleep_for(std::chrono::milliseconds(25));

    // 读取数据
    std::vector<uint8_t> recv;
    // 最多读取100字节（可根据情况调整）
    recv.resize(100);
    size_t len = serial.read_some(boost::asio::buffer(recv));
    recv.resize(len); // 实际长度

    // 打印原始数据
    std::cout << "原始响应数据: ";
    for (auto b : recv) {
        std::cout << std::hex << std::setw(2) << std::setfill('0') << (int)b << " ";
    }
    std::cout << std::dec << std::endl;

    // 定位起始位置
    size_t start_idx = 0;
    bool found = false;
    for (int attempt = 0; attempt < 5; ++attempt) {
        for (size_t i = 0; i + 1 < recv.size(); ++i) {
            if (recv[i] == 0xB8 && recv[i + 1] == 0x0B) {
                start_idx = i + 2;
                found = true;
                break;
            }
        }
        if (found) break;
        std::this_thread::sleep_for(std::chrono::milliseconds(10));
    }
    if (!found) {
        std::cout << "未找到触觉数据地址 B8 0B!!" << std::endl;
        return {};
    }

    // 解析每个手指（5个，每个10字节）
    const std::string fingers[] = { "little", "ring", "middle", "index", "thumb" };
    FingerDataMap finger_results;

    for (int i = 0; i < 5; ++i) {
        size_t base_idx = start_idx + i * 10;
        if (base_idx + 10 > recv.size()) {
            std::cout << "数据超出缓冲区范围" << std::endl;
            return {};
        }
        std::vector<uint16_t> data_bytes;

        // 读取6个低字节，6个高字节，组成3个值
        for (int j = 0; j < 3; ++j) {
            uint8_t low_byte = recv[base_idx + j * 2];
            uint8_t high_byte = recv[base_idx + j * 2 + 1];
            uint16_t value = low_byte | (high_byte << 8);
            data_bytes.push_back(value);
        }
        // 24位接近觉数据（3字节）
        uint8_t b0 = recv[base_idx + 6];
        uint8_t b1 = recv[base_idx + 7];
        uint8_t b2 = recv[base_idx + 8];
        uint32_t combined_24bit = b0 | (b1 << 8) | (b2 << 16);
        data_bytes.push_back(combined_24bit);

        std::cout << fingers[i] << " 数据: ";
        for (auto v : data_bytes) {
            std::cout << v << " ";
        }
        std::cout << std::endl;

        finger_results[fingers[i]] = data_bytes;
    }

    // 解析掌心18字节，组成9个数据
    size_t palm_start_idx = start_idx + 5 * 10;
    PalmDataMap palm_results;
    if (palm_start_idx + 18 <= recv.size()) {
        for (int j = 0; j < 9; ++j) {
            uint8_t b0 = recv[palm_start_idx + j * 2];     // 低字节
            uint8_t b1 = recv[palm_start_idx + j * 2 + 1]; // 高字节
            uint16_t value = b0 | (b1 << 8);
            std::string key = "plam_data_" + std::to_string(j + 1);
            palm_results[key] = value;
        }
    std::cout << "plam 数据：" << std::endl;
    for (const auto& kv : palm_results) {
	 std::cout << kv.first << ": " << kv.second << std::endl;
	}
         std::cout << std::endl;
    } else {
        std::cout << "掌心数据超出边界，无法读取" << std::endl;
    }
    
    return { finger_results, palm_results };
}

// 主函数
int main() {
    string port = "/dev/ttyUSB0";  // 根据实际情况修改串口名
    SerialPort serial(port, 115200);  // 打开串口

    string id_value = "01";

    // 写入寄存器示例
        write_register(serial, getAddressByName("mode"), id_value, {0, 0, 0, 0, 0, 0});
    this_thread::sleep_for(std::chrono::seconds(1));
    
    write_register(serial, getAddressByName("angleSet"), id_value, {900, 900, 900, 900, 1300, 1700});
    this_thread::sleep_for(std::chrono::seconds(1));

    write_register(serial, getAddressByName("angleSet"), id_value, {1720, 1720, 1720, 1720, 1350, 1700});
    this_thread::sleep_for(std::chrono::seconds(1));

    write_register(serial, getAddressByName("forceSet"), id_value, {6000, 6000, 6000, 6000, 6000, 6000});
    this_thread::sleep_for(std::chrono::seconds(1));

    // 读取寄存器示例
    read_register(serial, getAddressByName("angleSet"), id_value, 20);
    this_thread::sleep_for(std::chrono::seconds(1));
    read_register(serial, getAddressByName("angleAct"), id_value, 20);
    this_thread::sleep_for(std::chrono::seconds(1));
    read_register(serial, getAddressByName("forceAct"), id_value, 20);
    this_thread::sleep_for(std::chrono::seconds(1));

while (true) {
    auto start_time = std::chrono::steady_clock::now();

    auto [fingers, palms] = readTouchData(serial.getSerial()); 
    
    // 循环读取 法向力，切向力，切向力方向，接近觉
    auto end_time = std::chrono::steady_clock::now();
    auto elapsed = end_time - start_time;
    auto sleep_duration = std::chrono::milliseconds(20) - elapsed;

    if (sleep_duration > std::chrono::milliseconds(0)) {
        std::this_thread::sleep_for(sleep_duration);
    }
  }
    return 0;
}

