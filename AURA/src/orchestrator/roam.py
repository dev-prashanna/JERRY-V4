"""Background physical exploration with Luna decisions and local motion limits."""
from __future__ import annotations

import re
import threading
import time
from pathlib import Path
from datetime import datetime, timezone
from uuid import uuid4

from jerry_codex.exploration import Exploration, ExplorationError
from src.orchestrator.codex_bridge import CodexBridge


class RoamCoordinator:
    DURATION_S = 180
    CAPTURE_INTERVAL_S = 60
    MAX_MOVES = 60

    def __init__(self, service, exploration=None, planner=None, clock=None):
        self.service = service
        self.clock = clock or time.monotonic
        self.exploration = exploration or Exploration(
            aura_reader=lambda method, **params: service.dispatch(method, params),
            clock=self.clock,
        )
        self.exploration.MAX_SECONDS = self.DURATION_S
        self.exploration.MAX_MOVES = self.MAX_MOVES
        self.planner = planner or CodexBridge(timeout_s=15.0)
        self._lock = threading.RLock()
        self._cancel = threading.Event()
        self._thread = None
        self._state = None

    def start(self, label: str = 'unknown room', duration_s: int = 180,
              label_source: str = 'operator_conversation') -> dict:
        if not isinstance(duration_s, int) or not 1 <= duration_s <= self.DURATION_S:
            raise ValueError('duration_s must be an integer from 1 to 180')
        label = (label or 'unknown room').strip()[:120]
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                raise ExplorationError('A roam session is already active')
            self._cancel = threading.Event()
            now = self.clock()
            self._state = {
                'session_id': uuid4().hex, 'phase': 'arming', 'label': label,
                'label_source': label_source, 'started_at': datetime.now(timezone.utc).isoformat(),
                'deadline': now + duration_s, 'duration_s': duration_s,
                'move_attempts': 0, 'snapshots': [], 'last_direction': None,
                'fault': None, 'next_capture_s': 0,
            }
            try:
                mission = self.exploration.start()
                self.exploration.inspect(mission['session_id'], save_image=False)
                self._state['exploration_session_id'] = mission['session_id']
            except Exception as exc:
                self._state['phase'] = 'fault'
                self._state['fault'] = str(exc)
                try:
                    self.exploration.stop()
                except Exception:
                    pass
                raise
            state = self._public_state()
            self._thread = threading.Thread(target=self._run, name='jerry-roam', daemon=True)
            self._thread.start()
            return state

    def status(self) -> dict:
        with self._lock:
            return self._public_state()

    def set_label(self, label: str, source: str = 'operator_conversation') -> dict:
        label = label.strip()[:120]
        if not label:
            raise ValueError('label is empty')
        with self._lock:
            if not self._state or self._state['phase'] not in {'arming', 'roaming', 'capturing'}:
                raise ExplorationError('No active roam session')
            self._state['label'] = label
            self._state['label_source'] = source
            return self._public_state()

    def stop(self) -> dict:
        self._cancel.set()
        with self._lock:
            if self._state and self._state['phase'] in {'arming', 'roaming', 'capturing'}:
                self._state['phase'] = 'stopping'
        # STOP has its own path and does not wait for Luna or the worker.
        try:
            reply = self.exploration.stop()
        except Exception as exc:
            reply = {'error': str(exc), 'stop_acknowledged': False}
        return {**self.status(), 'stop': reply}

    def close(self) -> None:
        self.stop()
        self.planner.close()

    def _public_state(self) -> dict:
        if not self._state:
            return {'phase': 'stopped', 'session_id': None}
        data = dict(self._state)
        data['remaining_s'] = max(0, round(data.pop('deadline') - self.clock(), 1))
        data['snapshots'] = list(data['snapshots'])
        return data

    def _capture(self, reason: str) -> None:
        self.exploration.robot_factory().stop()
        frame = self.service.get_camera_frame(save_image=False)
        if frame.get('age_s', float('inf')) > 2.0:
            raise ExplorationError('Cannot save a stale scene frame')
        with self._lock:
            self._state['phase'] = 'capturing'
            label = self._state['label']
            source = self._state['label_source']
            session_id = self._state['session_id']
        result = self.service.memory_upsert_scene(
            label=label, capture_current=True,
            metadata={'roam_session_id': session_id, 'label_source': source,
                      'capture_reason': reason,
                      'captured_at_utc': datetime.now(timezone.utc).isoformat()},
        )
        scene = result['scene']
        with self._lock:
            self._state['snapshots'].append(scene['record_id'])
            self._state['phase'] = 'roaming'

    def _choose(self, inspection: dict) -> str:
        depth = inspection['depth']
        prompt = (
            'Internal JERRY exploration decision. You are Luna at medium effort. '
            'Do not call motor or exploration tools in this turn; the local controller executes '
            'your single decision after another fresh safety inspection. '
            'Inspect the camera image with your local image-view tool before choosing. '
            'If the image tool is unavailable, choose STOP. Relative inverse depth '
            'has 1=near and 0=far; sonar values are measurements, not collision interlocks. '
            'Only the front IR automatically stops a forward obstacle. Side and rear coverage '
            'is incomplete. If the image is unavailable or direction is uncertain, choose STOP. '
            'Reply with exactly one word: FORWARD, LEFT, RIGHT, or STOP.\n'
            f"Camera image path: {inspection['camera'].get('image_path')}\n"
            f"Depth grid: {depth.get('grid', {}).get('scores')}\n"
            f"Front IR blocked: {inspection.get('front_blocked')}\n"
            f"Sonar front/rear cm: {inspection.get('front_cm')}/{inspection.get('rear_cm')}\n"
            f"IMU: {inspection.get('imu')}"
        )
        try:
            response = self.planner.respond(prompt, cancel=self._cancel)
        finally:
            image_path = inspection['camera'].get('image_path')
            if image_path:
                image = Path(image_path)
                if image.parent.name.startswith('aura-capture-'):
                    image.unlink(missing_ok=True)
                    try:
                        image.parent.rmdir()
                    except OSError:
                        pass
        match = re.fullmatch(r'\s*(FORWARD|LEFT|RIGHT|STOP)\s*[.!]?\s*', response, re.I)
        if not match:
            raise ExplorationError(f'Luna returned no valid direction: {response[:120]}')
        return match.group(1).lower()

    def _run(self) -> None:
        fault = None
        try:
            session = self._state['exploration_session_id']
            if self._cancel.is_set():
                return
            self._capture('start')
            next_capture = self.clock() + self.CAPTURE_INTERVAL_S
            while not self._cancel.is_set():
                with self._lock:
                    deadline = self._state['deadline']
                    attempts = self._state['move_attempts']
                    self._state['next_capture_s'] = round(max(0, next_capture - self.clock()), 1)
                if self.clock() >= deadline or attempts >= self.MAX_MOVES:
                    break
                if self.clock() >= next_capture:
                    self._capture('minute')
                    next_capture += self.CAPTURE_INTERVAL_S
                    continue
                inspection = self.exploration.inspect(session)
                direction = self._choose(inspection)
                if self._cancel.is_set():
                    break
                if direction == 'stop':
                    self._cancel.wait(1.0)
                    continue
                # The inspection used for reasoning may have aged during model inference.
                # A fresh single-use inspection is required for the actual pulse.
                fresh = self.exploration.inspect(session, save_image=False)
                self.exploration.move(session, fresh['inspection_id'], direction)
                with self._lock:
                    self._state['move_attempts'] += 1
                    self._state['last_direction'] = direction
            if not self._cancel.is_set() and self.clock() >= next_capture - self.CAPTURE_INTERVAL_S:
                self._capture('end')
        except Exception as exc:
            if not self._cancel.is_set():
                fault = str(exc)
        finally:
            try:
                self.exploration.stop()
            except Exception as exc:
                fault = f'{fault or "STOP"}; STOP acknowledgement unavailable: {exc}'
            self.planner.close()
            with self._lock:
                if self._state:
                    self._state['fault'] = fault
                    self._state['phase'] = 'fault' if fault else 'finished'
