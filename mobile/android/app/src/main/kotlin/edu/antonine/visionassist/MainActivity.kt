package edu.antonine.visionassist

import android.content.Context
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.media.AudioManager
import android.os.BatteryManager
import android.os.Build
import android.os.SystemClock
import android.os.VibrationEffect
import android.os.Vibrator
import android.os.VibratorManager
import android.speech.tts.TextToSpeech
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.EventChannel
import io.flutter.plugin.common.MethodChannel
import java.util.Locale
import kotlin.math.sqrt

/**
 * Small native helpers used by the Flutter app, without extra packages:
 * vibration patterns, the battery level, the phone's own text-to-speech for
 * helper messages, and shake detection ("shake to ask").
 */
class MainActivity : FlutterActivity() {
    private var tts: TextToSpeech? = null
    private var ttsReady = false
    private var pendingSpeech: Pair<String, String>? = null
    private var shakeListener: SensorEventListener? = null

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        val messenger = flutterEngine.dartExecutor.binaryMessenger

        MethodChannel(messenger, "visionassist/device").setMethodCallHandler { call, result ->
            try {
                when (call.method) {
                    "vibrate" -> {
                        val timings = (call.arguments as? List<*>)
                            ?.mapNotNull { (it as? Number)?.toLong() }
                            ?: emptyList()
                        vibrate(timings)
                        result.success(null)
                    }
                    "battery" -> result.success(battery())
                    "raiseCallVolume" -> {
                        raiseCallVolume()
                        result.success(null)
                    }
                    "speak" -> {
                        speak(
                            call.argument<String>("text") ?: "",
                            call.argument<String>("language") ?: "en",
                        )
                        result.success(null)
                    }
                    "stopSpeaking" -> {
                        tts?.stop()
                        result.success(null)
                    }
                    else -> result.notImplemented()
                }
            } catch (error: Exception) {
                result.error("DEVICE", error.message, null)
            }
        }

        EventChannel(messenger, "visionassist/shake").setStreamHandler(
            object : EventChannel.StreamHandler {
                override fun onListen(arguments: Any?, events: EventChannel.EventSink) {
                    startShakeDetection(events)
                }

                override fun onCancel(arguments: Any?) {
                    stopShakeDetection()
                }
            },
        )
    }

    private fun vibrate(timings: List<Long>) {
        if (timings.size < 2) return
        val vibrator: Vibrator? = if (Build.VERSION.SDK_INT >= 31) {
            (getSystemService(Context.VIBRATOR_MANAGER_SERVICE) as? VibratorManager)?.defaultVibrator
        } else {
            getSystemService(Context.VIBRATOR_SERVICE) as? Vibrator
        }
        if (vibrator == null || !vibrator.hasVibrator()) return
        val pattern = timings.toLongArray()
        if (Build.VERSION.SDK_INT >= 26) {
            vibrator.vibrate(VibrationEffect.createWaveform(pattern, -1))
        } else {
            vibrator.vibrate(pattern, -1)
        }
    }

    /**
     * The helper call plays on Android's call volume, not the media volume.
     * Raise it to 90% when it is lower, so the helper can be heard outdoors.
     */
    private fun raiseCallVolume() {
        val audio = getSystemService(Context.AUDIO_SERVICE) as? AudioManager ?: return
        val stream = AudioManager.STREAM_VOICE_CALL
        val target = (audio.getStreamMaxVolume(stream) * 0.9).toInt().coerceAtLeast(1)
        if (audio.getStreamVolume(stream) < target) {
            audio.setStreamVolume(stream, target, 0)
        }
    }

    private fun battery(): Map<String, Any> {
        val manager = getSystemService(Context.BATTERY_SERVICE) as BatteryManager
        val level = manager.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY)
        val charging = if (Build.VERSION.SDK_INT >= 23) manager.isCharging else false
        return mapOf("level" to level, "charging" to charging)
    }

    private fun speak(text: String, language: String) {
        if (text.isBlank()) return
        val engine = tts
        if (engine != null && ttsReady) {
            say(engine, text, language)
            return
        }
        // The engine starts asynchronously: remember the latest message.
        pendingSpeech = Pair(text, language)
        if (engine == null) {
            tts = TextToSpeech(applicationContext) { status ->
                ttsReady = status == TextToSpeech.SUCCESS
                val pending = pendingSpeech
                pendingSpeech = null
                val current = tts
                if (ttsReady && pending != null && current != null) {
                    say(current, pending.first, pending.second)
                }
            }
        }
    }

    private fun say(engine: TextToSpeech, text: String, language: String) {
        engine.setLanguage(if (language == "fr") Locale.FRENCH else Locale.ENGLISH)
        engine.speak(text, TextToSpeech.QUEUE_FLUSH, null, "visionassist-helper")
    }

    private fun startShakeDetection(events: EventChannel.EventSink) {
        stopShakeDetection()
        val manager = getSystemService(Context.SENSOR_SERVICE) as? SensorManager ?: return
        val sensor = manager.getDefaultSensor(Sensor.TYPE_ACCELEROMETER) ?: return
        val listener = object : SensorEventListener {
            private var firstPeakAt = 0L
            private var lastShakeAt = 0L

            override fun onSensorChanged(event: SensorEvent) {
                val x = event.values[0] / SensorManager.GRAVITY_EARTH
                val y = event.values[1] / SensorManager.GRAVITY_EARTH
                val z = event.values[2] / SensorManager.GRAVITY_EARTH
                val force = sqrt(x * x + y * y + z * z)
                // Walking stays well below 2.5 g; a deliberate shake goes above.
                if (force < 2.7f) return
                val now = SystemClock.elapsedRealtime()
                if (now - lastShakeAt < 2500) return
                if (firstPeakAt == 0L || now - firstPeakAt > 800) {
                    firstPeakAt = now
                    return
                }
                // Two strong peaks within 0.8 s: a real shake.
                firstPeakAt = 0L
                lastShakeAt = now
                events.success(null)
            }

            override fun onAccuracyChanged(sensor: Sensor?, accuracy: Int) {}
        }
        manager.registerListener(listener, sensor, SensorManager.SENSOR_DELAY_GAME)
        shakeListener = listener
    }

    private fun stopShakeDetection() {
        val listener = shakeListener ?: return
        (getSystemService(Context.SENSOR_SERVICE) as? SensorManager)?.unregisterListener(listener)
        shakeListener = null
    }

    override fun onDestroy() {
        stopShakeDetection()
        tts?.shutdown()
        tts = null
        super.onDestroy()
    }
}
