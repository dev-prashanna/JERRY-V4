# JERRY autonomous exploration and labeled scene memory

**Status:** background coordinator and Luna medium decision path implemented in AURA. The mission has not been validated on the physical robot. All physical movement remains subject to fresh inspection, the firmware motion lease, front IR, and operator STOP.

## 1. Intended behavior

An operator can say, “This is the living room. Explore for three minutes.” JERRY acknowledges the request promptly, starts a bounded local exploration session, takes a scene photo while stopped, and takes another at each elapsed minute. Each photo is a separate memory record with a timestamp and the room label supplied in conversation. “Stop” immediately revokes the session and requests motor STOP.

JERRY has two complementary mechanisms. The firmware's front IR automatically blocks forward motion when it detects an obstacle. Luna at medium effort is the analysis and command agent: it reads camera frames, relative depth, IR status, and sensor measurements through JERRY's tools, then proposes each short move. Sonar readings are measurements, not an automatic collision stop. The JERRY multimodel dashboard remains the hub for explicit direction, duration, and speed commands. After the operator starts exploration, Luna may choose directions without a new spoken direction command for every step, while the operator continues talking and labeling scenes. Direct STOP always interrupts the session.

JERRY explores the visible area through short, inspected movements. **Luna (`gpt-6-luna`, medium effort) is the sole main agent for interpreting commands, reading sensor/tool reports, and deciding each requested direction.** The local controller enforces motion limits, STOP, and capture timing; it does not make independent exploration decisions. This feature does not construct a map, estimate a pose, measure distance traveled, return to a start point, or navigate to a named destination. A room label is a tag attached to a session or snapshot, not a verified physical location.

### Example session

| Elapsed time | JERRY action |
|---|---|
| 0 s | Accept the explicit exploration request, verify readiness, STOP, capture the first scene, then begin movement. |
| Between captures | Obtain fresh sensors and depth, choose one permitted direction, request one 350 ms motion lease at PWM 200 on both motors, request STOP, and inspect again. |
| 60 s and 120 s | Pause movement, request STOP, capture a fresh scene, store a new record, then resume if all movement gates still pass. |
| 180 s | Request STOP, capture a final scene if inputs are fresh, close the session, and report its results. |

The default session is **180 seconds**, at most **60 movement attempts**, and at most **four scheduled photos** at 0, 60, 120, and 180 seconds. These are proposed defaults for the new session coordinator. A later supervised validation may reduce the movement budget or pulse duration; it must not silently increase them.

## 2. End-to-end workflow

The flow below shows the proposed complete workflow. Luna handles the operator's intent and label, reads inspection results, and chooses each requested movement. A local coordinator enforces the mission deadline, waits for Luna's next decision, and handles scheduled captures and STOP independently. A slow or unavailable model causes a pause or session fault, never an unreviewed movement.

```mermaid
flowchart TD
    A[Operator speaks or uses dashboard] --> B{Direct stop request?}
    B -- Yes --> Z[Revoke mission and request ESP32 STOP]
    B -- No --> C[Whisper transcript to Luna medium]
    C --> D{Start exploration, change label, or ask status?}
    D -- Start --> E[Luna extracts duration and explicit room label]
    E --> F[Local coordinator checks camera, depth, ESP32, storage, and motor ownership]
    F --> G{Admission passed?}
    G -- No --> H[Report unavailable or unsafe input; keep motors stopped]
    G -- Yes --> I[Create session ID and start monotonic deadline]
    I --> J[Request STOP and capture initial fresh photo]
    J --> K{Photo saved?}
    K -- No --> Z
    K -- Yes --> L[Create separate scene memory record with UTC time and label source]
    L --> M[Local exploration loop]
    M --> N[Read latest ESP32 telemetry]
    M --> O[Read fresh camera frame and its relative-depth result]
    N --> P{All inputs fresh, valid, and safe?}
    O --> P
    P -- No --> Q[Request STOP, record reason, close as FAULT]
    P -- Yes --> R[Luna chooses one short forward or pivot step from inspection]
    R --> S[Set both PWM to 200; send ordered 350 ms firmware lease]
    S --> T[Request STOP; record acknowledgements]
    T --> U{Stop requested, fault, budget, or deadline?}
    U -- Fault or uncertain HTTP --> Q
    U -- Stop or budget reached --> V[STOP and finish session]
    U -- Continue --> W{A minute capture is due?}
    W -- No --> M
    W -- Yes --> X[STOP; capture fresh frame and add a new scene record]
    X --> Y{Capture saved and session healthy?}
    Y -- No --> Q
    Y -- Yes --> M
    D -- Change label --> AA[Store explicit operator label for future photos]
    AA --> M
    D -- Status --> AB[Return session state, ages, steps, label, and photo IDs]
    Z --> AC[Report stop acknowledgement status]
    Q --> AD[Report fault and saved snapshot IDs]
    V --> AE[Report requested steps and saved photos]
```

**Safety rule:** every movement decision uses newly checked data. Codex can request or stop a session, but an unavailable front IR, stale camera/depth, a camera fault, loss of the ESP32, or uncertain movement outcome ends motion until the operator starts a new session. Sonar readings are measurements, not collision stops.

## 3. Current implementation and the change required

| Area | Present code | Required addition |
|---|---|---|
| Luna conversation | `AURA/src/orchestrator/codex_bridge.py` sends voice turns to a persistent Luna medium Codex app server. It now uses `aura_roam_start/status/set_label/stop` for the background session. | Validate voice and tool behavior on the live dashboard. |
| Physical exploration | `AURA/src/orchestrator/roam.py` runs a 180-second background coordinator with a separate persistent Luna medium planner. `jerry_codex/exploration.py` checks each fresh inspection and executes 350 ms PWM 200 pulses. Sonar is measurement data; front IR is the obstacle stop. | Calibrate IR coverage and stopping distance during supervised physical trials. |
| ESP32 bridge | `robot_http.py` and `robot_http_mcp.py` read the firmware webserver and send ordered, leased motor requests. | One owner for all autonomous commands; a cached, timestamped sensor snapshot; a readiness check before each pulse. Preserve direct STOP independently of the mission loop. |
| Scene memory | `AURA/aura_mcp/service.py::memory_upsert_scene` captures a fresh frame, saves a private photo, and writes a `places_scenes` record. | Schedule captures each minute and create a **new record ID for each photo**. Reusing a record ID replaces its old photo. |
| Room labels | Conversation and persistent memory exist. | Bind an explicit current-room label to the active session and attach its source to each new snapshot. Permit a later explicit label change. |
| Simulation | Gazebo has a separate mission and local navigation path. | Use it for controller and fault tests; this document concerns the physical ESP32 path. |

The camera and ESP32 links must be live before a physical session. A host-side status entry alone does not prove that the board is currently connected. Configure `robot_url.txt` locally and verify live telemetry before physical movement.

## 4. Component ownership

```mermaid
flowchart TD
    User[Voice or dashboard request] --> Codex[Luna medium: interpret goal, inspect tools, decide direction]
    User --> Stop[Direct local STOP path]
    Codex --> Mission[Local exploration session coordinator]
    Mission --> Poller[ESP32 telemetry poller]
    ESP32[ESP32 HTTP webserver] --> Poller
    Camera[Phone camera and relative depth] --> Perception[Fresh frame and depth cache]
    Poller --> Gate[Local movement gate]
    Perception --> Gate
    Mission --> Gate
    Gate --> Driver[Single motor driver: PWM 200, 350 ms lease, STOP]
    Stop --> Driver
    Driver --> ESP32
    Mission --> Capture[Stationary scene capture every 60 s]
    Perception --> Capture
    Capture --> Memory[SQLite places_scenes and private photo files]
    Mission --> Events[Status and fault events]
    Events --> Codex
    Events --> Dashboard[JERRY dashboard]
```

- **Luna at medium effort** understands the operator's command, reads sensor and tool reports, assigns conversation-derived labels, decides each proposed direction, and explains progress.
- **The session coordinator** owns admission, timing, snapshot scheduling, move budgets, state transitions, and the single autonomous motor lease. It waits for a Luna decision and never invents the next direction.
- **The movement gate** checks mission ownership, fresh camera/depth, and the front IR state before executing Luna's proposed step. Sonar readings are measurements for status and direction choice, not collision protection.
- **The ESP32** enforces its own motion lease, ordered sequence numbers, front IR block, and motor-guard stop. Host STOP is sent after every pulse and on session cancellation.
- **AURA scene memory** owns photo files and metadata. Memory work occurs while the motors are stopped; a slow description step never extends a motor lease.

The dashboard's Luna exploration path and direct `aura_robot_move` use a shared cross-process motor lease, so two move requests cannot overlap. Manual movement is rejected while a roam session is active. STOP bypasses the lease and remains available. The ESP32 firmware also checks ordered motion requests and their lease duration.

## 5. Local session API

Add a small mission API to the existing AURA MCP server and dashboard:

| Operation | Input | Result |
|---|---|---|
| `aura_roam_start` | Optional duration up to 180 s; optional conversation-derived room label | Returns session ID, deadlines, budgets, and admission status. Never reports success merely because a worker thread was launched. |
| `aura_roam_status` | Session ID | Returns phase, last fresh sensor times, requested steps, captured snapshot IDs, current label, and fault reason. |
| `aura_roam_set_label` | Session ID, room label, source utterance ID | Changes the label for future captures; records who supplied it and when. |
| `aura_roam_stop` | Session ID or current session | Revokes motion authority, requests STOP immediately, and returns whether the HTTP STOP acknowledgement was received. |
| `aura_scene_search` | Label and optional time range | Returns matching scene records in timestamp order. |

`aura_roam_start` is an admission call. It checks that no other motor owner is active, the camera and depth are fresh, the board responds with the required firmware and guard state, and storage is writable. It then returns quickly. The coordinator runs after the spoken Codex turn finishes, so the current 18-second voice-response deadline cannot cancel a three-minute mission accidentally.

The words “Stop JERRY” and the dashboard STOP control take a direct local cancellation path. After speech transcription, the explicit stop intent is handled before a Codex request or scene-description job. A stop request never waits for a normal conversational answer.

The existing `aura_explore_inspect` and `aura_explore_move` tools can remain as bounded diagnostic/manual steps. The new coordinator may reuse their safety rules internally, but it must not recursively call the MCP server from its own movement loop.

The background coordinator now uses a separate persistent Luna medium session for movement decisions, so voice turns can proceed while it waits. It captures scenes while stopped and never extends a motor lease while Luna reasons. The older inspect/move tools remain available for bounded diagnostic steps outside a roam session.

## 6. Session state machine and scheduler

```text
STOPPED
  └─ explicit start + admission passed → ARMING
ARMING
  ├─ STOP, fresh inspection, initial photo saved → ROAMING
  └─ any failure → FAULT
ROAMING
  ├─ one permitted step completed → INSPECTING → ROAMING
  ├─ next 60-second capture due → CAPTURING → ROAMING
  ├─ operator Stop or budget reached → STOPPING → FINISHED
  └─ stale input, HTTP uncertainty, guard fault, blocked progress → FAULT
CAPTURING
  └─ motors stopped; store one fresh photo and metadata
FAULT
  └─ request STOP, revoke mission, preserve reason; require a new explicit start
```

The coordinator uses a monotonic clock for deadlines and UTC for memory timestamps. Scheduled captures are based on session start time, not on the number of steps, so a blocked robot still records the view at the next minute if the camera remains fresh. A capture is performed once per interval; a delayed worker does not create duplicate backfilled photos. The final capture occurs only after STOP has been requested and a fresh frame exists.

If every direction is rejected or no progress is possible for a short bounded period, the session ends with `BLOCKED` rather than spinning or repeatedly sending the same command. Automatic reverse is disabled in the first version.

## 7. Telemetry, perception, and motion contract

### Sensor snapshot

The host polls the ESP32 webserver directly. The present firmware exposes `/getSensorData` for guard, IR, IMU, and displayed ranges, and `/distances` for raw and filtered front/rear sonar values with validity and sample age. A host poller combines the two responses into one immutable snapshot with:

```text
host_received_monotonic, board_uptime_ms, HTTP round-trip time,
firmware ID, guard ready, motor fault, emergency stop, current motion,
front IR configured/detected/blocked,
front and rear raw_cm, filtered_cm, valid, sample_age_ms, echo status,
pitch, roll, yaw, IMU calibration status
```

The controller exposes the newest available sensor snapshot to Luna for each step decision. A single firmware endpoint returning these fields atomically would simplify the host reader later; it is not required to build the first version. ESP32 uptime and host time are recorded separately. They must not be subtracted as though they share a clock.

### Proposed initial movement gates

Before each direction command, require all of the following:

1. An explicitly authorized, unexpired session owns the motor channel; there is no competing manual command.
2. Firmware ID `jerry-ir-safety-1`, `safetyTaskReady=true`, `frontIrConfigured=true`, and no motor fault or emergency stop.
3. A fresh camera frame and a depth result tied to a fresh source frame; depth is a **relative inverse-depth score**, never a centimetre measurement.
4. Front IR clear before each forward pulse. A blocked or unavailable IR reading prevents forward motion.
5. Camera/depth may suggest a forward or pivot direction, and sonar may inform that choice or be displayed as a measurement. Neither is treated as a collision stop. No automatic backward step.
6. The previous pulse has expired or been stopped. Every new direction request has a newer sequence number and an explicit 350 ms firmware lease.

Measure the robot's travel and coast-down in 350 ms at PWM 200 during supervised trials. The front IR is the only obstacle-triggered stop; its detection range must cover the stopping distance. Side, rear, low, and IR-invisible obstacles may not trigger it, especially during pivots. Keep physical trials supervised and in a clear area.

The motion cycle is:

```text
read fresh board + camera/depth → give inspection to Luna → Luna chooses forward/left/right/STOP → validate
→ set both PWM channels to 200 → send one 350 ms ordered lease
→ request STOP → record acknowledgements → inspect fresh data again
```

An HTTP acknowledgement confirms receipt of a request, not wheel movement, travel distance, or physical stopping. A timed-out or uncertain direction request is never replayed automatically. STOP can be requested from a separate path even while a move is in progress.

The present firmware uses front IR as its obstacle stop. Sonar supplies telemetry only. The independent motor guard and timed lease limit how long an accepted command can run, but they cannot detect an obstacle missed by the front IR. This design supports supervised exploration; unattended roaming would require protection for the uncovered directions and obstacle types.

## 8. Scene capture and labeling

### Capture transaction

At each due time, the coordinator:

1. Revokes the current step and requests STOP. It does not capture while a movement request is active.
2. Obtains a fresh camera frame and records its frame ID and acquisition/receipt age.
3. Calls AURA scene memory to save the frame as a **new** `places_scenes` record. The record includes a unique snapshot ID, UTC capture time, session ID, room label, label source, and optional current relative-depth summary.
4. Adds a short visible-content description when available. Description generation may finish later and update that same snapshot with `capture_current=false`; it must never replace the saved image.
5. Appends the snapshot ID or a specific failure reason to the mission event log.

If the image is stale or saving fails, JERRY records the failure. A stale camera also prevents the next movement step. A failed initial photo ends the admitted session before its first movement; a later storage failure stops the mission rather than claiming that a photo was remembered. A later description update must preserve the original image path and capture metadata.

Example record:

```json
{
  "record_id": "pla_<unique-id>",
  "label": "living room",
  "description": "Sofa and a low table visible near the center.",
  "image_path": "<private memory asset path>",
  "created_at": "<UTC timestamp>",
  "metadata": {
    "session_id": "<mission-id>",
    "frame_id": "<camera-frame-id>",
    "label_source": "operator_conversation",
    "label_utterance_id": "<turn-id>",
    "capture_reason": "minute_1",
    "board_uptime_ms": 123456
  }
}
```

These fields fit the existing `places_scenes` table and its JSON metadata. The existing store already gives each newly inserted scene a unique ID and UTC `created_at` value. Search by label and time can use the compartment search plus metadata filtering; a dedicated query can be added if that proves slow.

### Conversation labels

- “This is the living room” or “We are in the living room” during an active session binds `living room` as an **operator-supplied session label** for future captures.
- “Actually, this is the study” changes the label from that point forward. Earlier photos remain unchanged unless the operator explicitly asks to correct them.
- With no supplied label, use `unknown room` and keep visual descriptions separate. Visible furniture can support a suggestion, but an image alone does not prove the room's identity.
- A label expires with its session. A later session does not inherit it merely because the robot was left nearby.
- If the robot may have crossed into another room without an operator update, the stored label remains clearly marked as a session label. It must not be presented as independently verified localization.

This yields useful queries such as “Show the living-room photos from this morning” or “What did JERRY see during the second minute?” without requiring a map.

## 9. Faults and observable status

Every session status includes `session_id`, state, label and source, elapsed/remaining time, move attempts, last direction and PWM, last sensor and frame ages, snapshot IDs, and the most recent reason for STOP. It distinguishes **requested** motion from verified motion. The dashboard shows the active session, next snapshot countdown, latest photo, and a prominent STOP control.

| Event | Required behavior |
|---|---|
| User says Stop, dashboard Stop, or ESP32 emergency-stop/fault signal | Revoke mission and request STOP immediately. Do not wait for Codex or image saving. |
| Camera/depth stale, guard fault, front IR blocked/unavailable, or board unreachable | Request STOP, enter FAULT, and require a new explicit start after the cause is resolved. |
| Sonar invalid/stale | Mark the measurement unavailable; do not claim a measured clearance or use it to select a direction. |
| Direction HTTP timeout or STOP acknowledgement missing | Treat physical outcome as uncertain, request STOP if possible, end the session, and do not retry the move. |
| Codex response or connection fails | The local mission still obeys its own deadline, sensor gates, and STOP path. Codex cannot extend a lease through silence. |
| Storage full or photo write fails | Keep motors stopped, record the failure, and end the session. |
| Session time or move budget expires | STOP and close the session. Report requested steps and stored photos, not assumed travel. |

## 10. Implementation sequence

1. **Mission coordinator and motor gateway:** add a background session with `start/status/stop`, a 180-second deadline, a 60-attempt cap, and local timer-driven stepping. Route existing manual tools through the same gateway so one process owns motor commands and sequence numbers.
2. **Snapshot scheduler:** take a stopped initial photo and one at each elapsed minute. Create a new scene record per photo; save metadata and failures. Add query support by label and time.
3. **Label binding:** extract explicit present-room statements from conversation into the active session. Record the utterance ID and do not relabel earlier snapshots implicitly.
4. **Sensor cache and gates:** poll the ESP32 locally, expose sonar validity as measurement metadata, tie depth to its camera frame, require a clear front IR for forward pulses, and enforce the 350 ms PWM 200 pulse contract.
5. **Dashboard and Luna tools:** expose mission state, next capture time, last photo, and STOP. Give the spoken Stop intent a direct local path. Luna admits or labels sessions, reads inspections, decides each move, and reports outcomes; the local loop handles deadlines and captures independently of voice turns.
6. **Validation:** test with a fake board and camera, then motors disabled against the live HTTP endpoints, then supervised short physical trials. Measure actual travel, IR detection range, and stop response at PWM 200.

### Acceptance checks

- An explicit start returns a session ID quickly; no movement occurs before a fresh, valid inspection.
- A three-minute session produces separate photos at approximately 0, 60, 120, and 180 seconds when fresh video and storage are available. Every photo retains its own image path and UTC timestamp.
- A conversation label applies to later snapshots and can be changed during the session. Unknown scenes stay unknown.
- Every accepted movement request is bounded to 350 ms at PWM 200 and followed by a STOP request. The firmware lease still expires if host STOP is lost.
- Stop, stale camera/depth, unavailable front IR, connection loss, or mission expiry prevents further automatic movement. Invalid sonar is reported as unavailable measurement. An uncertain request is never resent.
- A finished report counts requested steps and saved snapshots and includes failures. It never claims measured distance or confirmed physical wheel movement without independent evidence.

## 11. Source references

- [Current Codex exploration tools](../jerry_codex/exploration.py)
- [AURA MCP tool definitions](../AURA/aura_mcp/server.py)
- [Scene capture and storage service](../AURA/aura_mcp/service.py)
- [Scene memory schema and search](../AURA/src/memory/compartments.py)
- [ESP32 HTTP client](../robot_http.py) and [manual physical MCP bridge](../robot_http_mcp.py)
- [Current firmware motor guard and HTTP endpoints](../esp32-robot-safety/src/main.cpp)
- [Firmware IR safety policy](../esp32-robot-safety/src/SafetyPolicy.h) and [sonar telemetry policy](../esp32-robot-safety/src/DistanceTelemetry.h)
