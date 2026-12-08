# ruff: noqa: UP035
from math import cos, sin
from typing import Generator, Sequence  # pyright: ignore[reportDeprecated]

from devices.flame import Flame
from devices.ultrasonic import Ultrasonics
from geometry import Pose2d
from libml import LibML
from libml.op import Print


class UltrasonicReadings:
    def __init__(self, us: Ultrasonics) -> None:
        self.front_cm = us.front_cm
        self.left_cm = us.left_cm
        self.right_cm = us.right_cm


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

        BLIND_MAX = 5
        pose = ml.pose()

        if pose is not None:
            self.blind = 0

        if pose is None and self.pose is not None and self.blind < BLIND_MAX:
            APPROX_SPEED = 0.01 / 20

            dl = motors[1] * APPROX_SPEED * deltime
            dr = motors[0] * APPROX_SPEED * deltime

            ds = (dl + dr) / 2.0
            dt = (dr - dl) / 0.16

            x = self.pose.x
            y = self.pose.y
            theta = self.pose.radians

            if abs(dt) < 1e-9:
                pose = Pose2d.from_trio(
                    x + ds * cos(theta),
                    y + ds * sin(theta),
                    theta + dt,
                )
            else:
                r = ds / dt
                pose = Pose2d.from_trio(
                    x + r * (sin(theta + dt) - sin(theta)),
                    y + r * (cos(theta) - cos(theta + dt)),
                    theta + dt,
                )

            self.blind += 1
            res = f"{self.blind}/{BLIND_MAX}: {self.pose} to {pose} with {motors}"

        self.pose = pose
        self.flames = [fl.read() for fl in flames]
        self.us = UltrasonicReadings(us)
        self.dt = deltime

        return res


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
