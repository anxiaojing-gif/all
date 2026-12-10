from ...models import GripperState, ToolHealth

READ_POSITION = 0x92
READ_STATUS = 0x9A


class DaimonTransport:
    def __init__(self, settings):
        import grpc
        from dm_lingkong_grip_sdk import can_service_pb2, can_service_pb2_grpc

        self.grpc = grpc
        self.messages = can_service_pb2
        self.can_id = settings["can_id"]
        self.timeout = settings["io_timeout_ms"] / 1000
        self.channel = grpc.insecure_channel(settings["endpoint"])
        self.stub = can_service_pb2_grpc.CanServiceStub(self.channel)
        try:
            if settings["initialize_can"]:
                request = self.messages.CanInitRequest(
                    interface=settings["interface"], bitrate=settings["bitrate"],
                    loopback=False, recv_own_msgs=False,
                )
                result = self.stub.InitCan(request, timeout=self.timeout)
                if not result.success:
                    raise OSError(f"夹爪 CAN 初始化失败：{result.message}")
        except grpc.RpcError as error:
            self.close()
            raise OSError(f"夹爪 gRPC 初始化失败：{error.details()}") from error
        except OSError:
            self.close()
            raise

    def close(self):
        self.channel.close()

    def read_frame(self, opcode):
        request = self.messages.CanRecvRequest(
            timeout_ms=max(1, int(self.timeout * 1000)), can_id_filter=self.can_id,
        )
        responses = None
        try:
            responses = self.stub.RecvCan(request, timeout=self.timeout * 2)
            command = self.messages.CanMessage(can_id=self.can_id, data=bytes((opcode,)) + bytes(7))
            result = self.stub.SendCan(command, timeout=self.timeout)
            if not result.success:
                raise OSError(f"夹爪读取请求失败：{result.message}")
            for response in responses:
                if (
                    response.can_id == self.can_id and not response.is_rtr and not response.is_extended
                    and len(response.data) == 8 and response.data[0] == opcode
                ):
                    return response.data
            raise TimeoutError("未收到匹配的夹爪反馈")
        except self.grpc.RpcError as error:
            raise OSError(f"夹爪 gRPC 读取失败：{error.details()}") from error
        finally:
            if responses is not None:
                responses.cancel()


def read_gripper(transport, settings):
    data = transport.read_frame(READ_POSITION)
    encoder = int.from_bytes(data[1:], "little", signed=True)
    calibration = settings.get("calibration")
    opening = None
    if calibration is not None:
        opening = 100 * (1 - (encoder - calibration["open_encoder"]) / calibration["travel_counts"])
    yield GripperState(encoder, opening)
    data = transport.read_frame(READ_STATUS)
    yield ToolHealth(
        (data[7],), temperature_c=data[1], current_raw=int.from_bytes(data[4:6], "little"),
    )
