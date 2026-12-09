# ruff: noqa: UP035
from math import inf
from typing import Callable, Generator  # pyright: ignore[reportDeprecated]

from geometry import PIDController, Pose2d, Rotation2d, Transform2d
from libml.op import MissionCandles
from mission.io import Inputs, Outputs, Routine

DRIVE_KP = 2.50
DRIVE_KI = 0.01
DRIVE_KD = 0.0
DRIVE_TOLERANCE = 0.015

TURN_KP = 0.4
TURN_KI = 0.001
TURN_KD = 0.0
TURN_TOLERANCE = 0.02

US_KP = DRIVE_KP / 100
US_KI = DRIVE_KI / 100
US_KD = DRIVE_KD / 100
US_TOLERANCE = DRIVE_TOLERANCE * 100
US_NO_ECHO_SPEED = 0.3  # forward speed while the front ultrasonic gets no echo

HEADING_KP = 0.6
HEADING_KI = 0.0
HEADING_KD = 0.0


def turn(ccw: float) -> tuple[float, float]:
    """Motor outputs to spin in place. Positive `ccw` turns counter-clockwise (increasing theta)."""
    return (ccw, -ccw)


def heading_hold_pid(heading: Rotation2d) -> PIDController:
    return PIDController(
        HEADING_KP, HEADING_KI, HEADING_KD, heading.radians, 0.0, is_angular=True
    )


def drive_straight(
    forward: float, heading_pid: PIDController, pose: Pose2d | None
) -> tuple[float, float]:
    correction = heading_pid.calculate(pose.radians) if pose is not None else 0.0
    headroom = max(0.0, 1.0 - abs(correction))
    forward = max(-headroom, min(headroom, forward))
    right, left = turn(correction)
    return (forward + right, forward + left)


def helper_require_pose(
    ins: Inputs | None = None,
) -> Generator[Outputs, Inputs, Pose2d]:
    if ins is None:
        ins = yield Outputs()

    x = 0
    while ins.pose is None:
        messages = ["Lost! Vision system cannot see us!"] if x == 0 else []
        ins = yield Outputs(messages=messages)
        x += 1
        x %= 10

    return ins.pose


def helper_wait_ms(
    millis: int, callback: Callable[[Inputs], None] = lambda ins: None
) -> Generator[Outputs, Inputs, int]:
    waited = 0
    while waited < millis:
        ins = yield Outputs()

        callback(ins)
        waited += ins.dt

    return waited


def helper_rotate_to(
    theta: Rotation2d, outputs: Outputs | None = None
) -> Generator[Outputs, Inputs, Inputs]:
    pid = PIDController(
        TURN_KP, TURN_KI, TURN_KD, theta.radians, TURN_TOLERANCE, is_angular=True
    )

    ins = yield outputs if outputs is not None else Outputs()
    spent = 0

    fresh = False
    while not (fresh and pid.at_target()):
        fresh = not ins.pose_is_reckoned
        pose = yield from helper_require_pose(ins)
        calc = pid.calculate(pose.radians)
        ins = yield Outputs(motors=turn(calc))
        spent += ins.dt

        if spent > 10000:
            yield Outputs(messages=[f"Rotate 10s timeout, error={theta - pose.rotate}"])
            break

    return (yield Outputs(motors=(0, 0), messages=["Done rotate!"]))


def helper_translate(
    dist: float, outputs: Outputs | None = None
) -> Generator[Outputs, Inputs, Inputs]:
    pid = PIDController(DRIVE_KP, DRIVE_KI, DRIVE_KD, dist, DRIVE_TOLERANCE)

    ins = yield outputs if outputs is not None else Outputs()
    initial = yield from helper_require_pose(ins)
    heading_pid = heading_hold_pid(initial.rotate)
    spent = 0

    fresh = False
    while not (fresh and pid.at_target()):
        fresh = not ins.pose_is_reckoned
        pose = yield from helper_require_pose(ins)
        delta = pose.transform - initial.transform
        progress = delta.x * initial.rotate.cos() + delta.y * initial.rotate.sin()
        output = pid.calculate(progress)
        ins = yield Outputs(motors=drive_straight(output, heading_pid, pose))
        spent += ins.dt

        if spent > 10000:
            yield Outputs(messages=[f"Translate 10s timeout, error={dist - progress}"])
            break

    return (yield Outputs(motors=(0, 0), messages=["Done translate!"]))


def helper_translate_us(
    front_cm: float, heading: Rotation2d, ins: Inputs | None = None
) -> Generator[Outputs, Inputs, Inputs]:
    """Drive until the front ultrasonic reads `front_cm`, holding `heading`."""
    pid = PIDController(US_KP, US_KI, US_KD, front_cm, US_TOLERANCE)
    heading_pid = heading_hold_pid(heading)

    if ins is None:
        ins = yield Outputs()
    spent = 0

    since_log = 0
    while not pid.at_target():
        reading = ins.us.front_cm
        if reading == inf:
            forward = US_NO_ECHO_SPEED
        else:
            forward = -pid.calculate(reading)

        messages = []
        since_log += ins.dt
        if since_log >= 500:
            since_log = 0
            messages = [f"US front={reading:.1f}cm forward={forward:.2f}"]

        ins = yield Outputs(
            motors=drive_straight(forward, heading_pid, ins.pose), messages=messages
        )
        spent += ins.dt

        if spent > 10000:
            yield Outputs(
                messages=[
                    f"US translate 10s timeout, error={front_cm - ins.us.front_cm}"
                ]
            )
            break

    return (yield Outputs(motors=(0, 0), messages=["Done US translate!"]))


def helper_navigate(to: Pose2d) -> Generator[Outputs, Inputs, Inputs]:
    initial = yield from helper_require_pose()
    atan = (to.transform - initial.transform).atan2()
    yield from helper_rotate_to(atan)
    yield from helper_translate((initial.transform - to.transform).hypot())
    return (yield from helper_rotate_to(to.rotate))


def dbg_print_pose_forever() -> Routine:
    while True:
        pose = yield from helper_require_pose()
        yield Outputs(messages=[f"{pose}"])


def dbg_turn_sign() -> Routine:
    while True:
        pose = yield from helper_require_pose()
        yield Outputs(motors=turn(0.3), messages=[f"{pose.radians}"])


MISSION_LINE_X = 0.5
ARENA_HEIGHT = 2.0


def to_mission_site() -> Routine:
    ABS_MISSION_FACING = Rotation2d.QUARTER
    MISSION_US = 2.0

    ins = yield Outputs(messages=["Initialized"])
    pose = yield from helper_require_pose(ins)

    side = 1.0 if pose.y < 1.0 else -1.0
    ins = yield from helper_navigate(
        Pose2d(Transform2d.fromxy(MISSION_LINE_X, pose.y), ABS_MISSION_FACING * side)
    )
    ins = yield Outputs(motors=(0, 0), messages=["Completed face mission"])
    ins = yield from helper_translate_us(MISSION_US, ABS_MISSION_FACING * side, ins)
    ins = yield Outputs(motors=(0, 0), messages=["Completed at mission"])

    # TODO: ML!!!!
    return perform_mission()


def perform_mission() -> Routine:
    SERVO_MILLIS = 5000

    ins = yield Outputs(servo_degrees=180)
    flames = list(ins.flames)

    def update_flames(ins: Inputs):
        for i, fl in enumerate(ins.flames):
            flames[i] = flames[i] or fl

    yield from helper_wait_ms(SERVO_MILLIS, update_flames)
    total = sum(flames)

    yield Outputs(messages=[MissionCandles(total)], servo_degrees=180)
    yield from helper_wait_ms(SERVO_MILLIS)

    yield from helper_navigate(Pose2d.from_trio(MISSION_LINE_X, ARENA_HEIGHT / 2, 0))
    yield from helper_translate(0.05)

    return circumvent_rows()


def navigate_rows(row: int = 0) -> Routine:
    """Row should be [0, 1] inclusive"""

    BETWEEN_OBS = 0.5
    BETWEEN_ROWS = 0.8

    ins = yield from helper_translate(BETWEEN_ROWS)

    if ins.us.front_cm <= 10:
        # try turning upfield
        yield from helper_rotate_to(Rotation2d.QUARTER)
        ins = yield from helper_translate(BETWEEN_OBS)

        if ins.us.right_cm <= 10:
            yield from helper_rotate_to(Rotation2d.THREE_QUARTER)
            yield from helper_translate(BETWEEN_OBS * 2)

        yield from helper_rotate_to(Rotation2d.ZERO)

    if row == 1:
        return navigate_to_end()

    return navigate_rows(1)


def circumvent_rows() -> Routine:
    """Row should be [0, 1] inclusive"""

    pose = yield from helper_require_pose()
    yield from helper_navigate(Pose2d.from_trio(pose.x, 0.2, 0))
    yield from helper_navigate(Pose2d.from_trio(2.8, 0.2, 0))

    return navigate_to_end()


def navigate_to_end() -> Routine:
    yield from helper_navigate(Pose2d.from_trio(2.8, 3 * ARENA_HEIGHT / 4, 0))
    yield from helper_translate(1)

    return final()


def final() -> Routine:
    """Since the state machine doesn't handle stopping, we can return this in order to effectively stop the machine"""
    yield Outputs(messages=["Program completed"], motors=(0, 0))

    while True:
        yield Outputs()
