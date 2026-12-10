# One high-level operation in a panel-control workflow.
uint8 MOVE_ARM=0
uint8 OPEN_GRIPPER=1
uint8 HOLD_GRIPPER=2

uint8 action
string name
string pose_name
float64[7] joints_rad
int32 gripper_target
int32 gripper_min
int32 gripper_max
bool allow_contact_stop
uint8 speed_percent
bool trajectory_connect
