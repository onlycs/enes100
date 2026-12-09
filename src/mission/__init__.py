# ruff: noqa: UP035

import asyncio
import logging
import time
from typing import Callable

from machine import Pin

from devices.flame import Flame
from devices.motor import Drivetrain
from devices.servo import DS3218
from devices.ultrasonic import Ultrasonics
from libml import LibML
from mission.io import Inputs, Outputs, Routine
from mission.states import to_mission_site

EVENT_LOOP_MS = 20


def _initial_state(actual: Callable[[], Routine]) -> Routine:
    yield Outputs()
    return actual()


class StateMachine:
    log: logging.Logger = logging.getLogger("MissionFLO")

    def __init__(
        self,
        ml: LibML,
        flames: list[Flame],
        us: Ultrasonics,
        drive: Drivetrain,
        servo: DS3218,
        led: Pin,
        init: Callable[[], Routine] = to_mission_site,
    ):
        self.state = _initial_state(init)
        self.ml = ml
        self.flames = flames
        self.us = us
        self.drive = drive
        self.servo = servo
        self.last_tick = time.ticks_ms()
        self.led = led
        self.ins = Inputs()
        self.motors = (0.0, 0.0)

        led.on()
        next(self.state)

    async def tick(self):
        dt = time.ticks_diff(time.ticks_ms(), self.last_tick)
        self.last_tick = time.ticks_ms()

        msg = self.ins.update(self.ml, self.flames, self.us, dt, self.motors)
        outs: Outputs

        try:
            outs = self.state.send(self.ins)
        except StopIteration as stopped:
            self.state = stopped.value
            outs = next(self.state)

        if msg is not None:
            outs.messages.append(msg)

        # Motors hold their last command when outs.motors is None, so only track real changes.
        if outs.motors is not None:
            self.motors = outs.motors
            self.drive.set(*outs.motors)

        if outs.servo_degrees is not None:
            self.servo.write_angle(outs.servo_degrees)

        [print(message) for message in outs.messages]
        await asyncio.gather(*[self.ml.print(message) for message in outs.messages])

    async def begin(self):
        while True:
            self.led.toggle()
            await self.tick()

            dur = EVENT_LOOP_MS
            sch = time.ticks_add(self.last_tick, dur)
            rem = time.ticks_diff(sch, time.ticks_ms())
            ela = dur - rem

            if rem < 0:
                self.log.warning(f"State overrun. Elapsed {ela} > {dur}ms")
                continue

            await asyncio.sleep_ms(rem)
