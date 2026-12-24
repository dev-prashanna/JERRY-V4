package org.jerry.phonecamera;

import android.content.Context;
import android.hardware.Sensor;
import android.hardware.SensorEvent;
import android.hardware.SensorEventListener;
import android.hardware.SensorManager;
import android.os.SystemClock;

/** Brief local face reactions to phone motion; no network or model latency. */
final class MotionReaction implements SensorEventListener {
    static final int NONE = 0, STARTLED = 1, DIZZY = 2;
    private final SensorManager sensors;
    private Sensor gyro, acceleration;
    private boolean registered;
    private boolean rawAcceleration;
    private float gravityX, gravityY, gravityZ;
    private long lastShakePeak, rotationSince, expiresAt;
    private int reaction = NONE;

    MotionReaction(Context context) {
        sensors = (SensorManager) context.getSystemService(Context.SENSOR_SERVICE);
    }

    void start() {
        if (sensors == null || registered) return;
        gyro = sensors.getDefaultSensor(Sensor.TYPE_GYROSCOPE);
        acceleration = sensors.getDefaultSensor(Sensor.TYPE_LINEAR_ACCELERATION);
        rawAcceleration = acceleration == null;
        if (rawAcceleration) acceleration = sensors.getDefaultSensor(Sensor.TYPE_ACCELEROMETER);
        if (gyro != null) sensors.registerListener(this, gyro, SensorManager.SENSOR_DELAY_GAME);
        if (acceleration != null) sensors.registerListener(this, acceleration, SensorManager.SENSOR_DELAY_GAME);
        registered = true;
    }

    void stop() {
        if (sensors != null) sensors.unregisterListener(this);
        registered = false;
        reaction = NONE;
        expiresAt = 0;
        rotationSince = 0;
        lastShakePeak = 0;
    }

    int current(long now) {
        if (now >= expiresAt) reaction = NONE;
        return reaction;
    }

    private void trigger(int kind, long durationMs, long now) {
        // A jolt takes priority over dizziness until its short reaction ends.
        if (kind == DIZZY && reaction == STARTLED && now < expiresAt) return;
        reaction = kind;
        expiresAt = now + durationMs;
    }

    @Override public void onSensorChanged(SensorEvent event) {
        long now = SystemClock.elapsedRealtime();
        float x = event.values[0], y = event.values[1], z = event.values[2];
        if (event.sensor.getType() == Sensor.TYPE_GYROSCOPE) {
            float speed = (float) Math.sqrt(x*x + y*y + z*z);
            if (speed > 2.3f) {
                if (rotationSince == 0) rotationSince = now;
                if (now - rotationSince > 180) trigger(DIZZY, 1800, now);
            } else if (speed < 1.2f) rotationSince = 0;
            return;
        }
        if (rawAcceleration) {
            gravityX = gravityX*.88f + x*.12f;
            gravityY = gravityY*.88f + y*.12f;
            gravityZ = gravityZ*.88f + z*.12f;
            x -= gravityX; y -= gravityY; z -= gravityZ;
        }
        float jolt = (float) Math.sqrt(x*x + y*y + z*z);
        if (jolt > 18f || (jolt > 10f && now - lastShakePeak < 550)) {
            trigger(STARTLED, 1250, now);
            lastShakePeak = 0;
        } else if (jolt > 10f) {
            lastShakePeak = now;
        }
    }

    @Override public void onAccuracyChanged(Sensor sensor, int accuracy) { }
}
