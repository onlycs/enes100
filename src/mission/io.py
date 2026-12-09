# ruff: noqa: UP035
from math import cos, inf, pi, sin
from typing import Generator, Sequence  # pyright: ignore[reportDeprecated]

from devices.flame import Flame
from devices.ultrasonic import Ultrasonics
from geometry import Pose2d
from libml import LibML
from libml.op import Print

BLIND_MAX = 5
MOTOR_RPM = 160
WHEEL_DIAMETER = 0.060
SPEED_PER_UNIT = MOTOR_RPM * pi * WHEEL_DIAMETER / 60_000
WHEEL_BASE = 0.16


def _clamp(x: float) -> float:
    return max(-1.0, min(1.0, x))


def _estimate(pose: Pose2d, motors: tuple[float, float], millis: int) -> Pose2d:
    dr = _clamp(motors[0]) * SPEED_PER_UNIT * millis
    dl = _clamp(motors[1]) * SPEED_PER_UNIT * millis

    ds = (dl + dr) / 2.0
    dtheta = (dr - dl) / WHEEL_BASE
    x, y, theta = pose.trio

    if abs(dtheta) < 1e-9:
        return Pose2d.from_trio(x + ds * cos(theta), y + ds * sin(theta), theta)

    r = ds / dtheta
    return Pose2d.from_trio(
        x + r * (sin(theta + dtheta) - sin(theta)),
        y + r * (cos(theta) - cos(theta + dtheta)),
        theta + dtheta,
    )


def _no_echo_to_inf(cm: float) -> float:
    """The driver reports 0 for no echo (nothing in range, bad angle, or no measurement
    yet). Treat that as "nothing there" so `<= threshold` checks don't see an obstacle."""
    return cm if cm > 0 else inf


class UltrasonicReadings:
    def __init__(self, us: Ultrasonics) -> None:
        """Distances in cm; `inf` when the sensor got no echo."""
        self.front_cm = _no_echo_to_inf(us.front_cm)
        self.left_cm = _no_echo_to_inf(us.left_cm)
        self.right_cm = _no_echo_to_inf(us.right_cm)


class Inputs:
    def __init__(self) -> None:
        """Reads a snapshots of inputs from devices"""

        self.pose: Pose2d | None = None
        self.flames: list[bool] = []
        self.us: UltrasonicReadings = None  # pyright: ignore[reportAttributeAccessIssue]
        self.dt = 0
        self.blind = 0

    def update(
        self,
        ml: LibML,
        flames: list[Flame],
        us: Ultrasonics,
        deltime: int,
        motors: tuple[float, float],
    ) -> str | None:
        res = None

        pose = ml.pose()

        if pose is not None:
            self.blind = 0
        elif self.pose is not None and self.blind < BLIND_MAX:
            pose = _estimate(self.pose, motors, deltime)
            self.blind += 1
            res = f"{self.blind}/{BLIND_MAX}"

        self.pose = pose
        self.flames = [fl.read() for fl in flames]
        self.us = UltrasonicReadings(us)
        self.dt = deltime

        return res

    @property
    def pose_is_reckoned(self) -> bool:
        return self.blind != 0


class Outputs:
    def __init__(
        self,
        *,
        messages: Sequence[Print | str] | None = None,
        motors: tuple[float, float] | None = None,
        servo_degrees: float | None = None,
    ) -> None:
        self.messages = list(messages) if messages is not None else []
        self.motors = motors
        self.servo_degrees = servo_degrees


Routine = Generator[Outputs, Inputs, "Routine"]
