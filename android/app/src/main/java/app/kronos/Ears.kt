package app.kronos

import android.annotation.SuppressLint
import android.content.Context
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.os.PowerManager
import android.os.Process
import android.util.Log
import com.k2fsa.sherpa.onnx.OnlineStream
import org.json.JSONObject
import kotlin.math.sqrt

/**
 * The only thing that uses the microphone. It waits for "Hey Kronos", then writes down what follows.
 * One stream of sound does both, so "Hey Kronos, what's next?" works in one breath. Sound is never saved.
 */
class Ears(private val context: Context) {
    private enum class Mode { WAIT, COMMAND, TEACH }

    private val models = Models(context.assets)
    private val cpu = context.getSystemService(PowerManager::class.java).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "kronos:listening")
    private var thread: Thread? = null

    /** Set while the background service runs. Called on the listening thread when the name is heard; false means it shouldn't answer now. */
    @Volatile var onCalled: (() -> Boolean)? = null

    /** The page speaks, so what comes in is mostly its own voice. */
    @Volatile var speaking = false
    @Volatile private var wanted: Mode? = null
    @Volatile private var finish = false
    @Volatile private var page = Engine.MAIN

    /** Starts the thread when there is something to listen for. */
    @Synchronized
    private fun wake() {
        if (thread?.isAlive != true && Engine.settings.microphone) thread = Thread(::listen, "ears").apply { start() }
    }

    fun startWaiting(called: () -> Boolean) {
        onCalled = called
        wake()
    }

    fun stopWaiting() { onCalled = null }

    /** Listens for one message, without the name first. */
    fun command(forPage: String) {
        page = forPage
        finish = false
        wanted = Mode.COMMAND
        wake()
    }

    /** The user says they are done, or the page went away. */
    fun finish(cancel: Boolean = false) {
        if (cancel) wanted = null
        cancelled = cancel
        finish = true
    }
    @Volatile private var cancelled = false

    fun teach() {
        finish = false
        wanted = Mode.TEACH
        wake()
    }

    private fun tell(state: String, heard: String = "") = Engine.tellEars(JSONObject().put("state", state).put("heard", heard).toString())

    @SuppressLint("MissingPermission") // checked in wake()
    private fun listen() {
        Process.setThreadPriority(Process.THREAD_PRIORITY_AUDIO)
        val least = AudioRecord.getMinBufferSize(RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
        val microphone = AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, maxOf(least, RATE * 4))
        try {
            check(microphone.state == AudioRecord.STATE_INITIALIZED) { "The microphone is not available." }
            cpu.acquire()
            microphone.startRecording()
            Thread({ runCatching { models.warmUp() } }, "warm up").start()
            Listener(microphone).run()
        } catch (error: Exception) {
            Log.e(Engine.TAG, "Listening stopped", error)
            wanted = null
            tell("off")
        } finally {
            runCatching { microphone.stop() }
            microphone.release()
            if (cpu.isHeld) cpu.release()
        }
        if (onCalled != null || wanted != null) { // something asked for it while it was stopping, or the microphone was taken
            Thread.sleep(2000)
            synchronized(this) { thread = null }
            wake()
        }
    }

    private inner class Listener(private val microphone: AudioRecord) {
        private val raw = ShortArray(STEP)
        private val recent = ArrayDeque<FloatArray>() // the last seconds, so the start of a question isn't lost
        private var stream: OnlineStream? = null
        private var noise = 0.01f // how loud the room is
        private var quiet = 0 // steps since something was louder than the room

        private fun read(): FloatArray? {
            var got = 0
            while (got < STEP) {
                val n = microphone.read(raw, got, STEP - got)
                check(n >= 0) { "The microphone stopped ($n)." }
                got += n
            }
            return FloatArray(STEP) { raw[it] / 32768f }
        }

        private fun remember(sound: FloatArray) {
            recent.addLast(sound)
            while (recent.size > BEFORE) recent.removeFirst()
        }

        fun run() {
            tell("waiting")
            while (true) {
                when (wanted) {
                    Mode.COMMAND -> { wanted = null; command(called = false) }
                    Mode.TEACH -> { wanted = null; learn() }
                    else -> {
                        val called = onCalled ?: break
                        if (waitForName() && called()) {
                            page = Engine.POPUP.takeIf { !MainActivity.visible } ?: Engine.MAIN
                            command(called = true)
                        }
                    }
                }
            }
            stream?.release()
            tell("off")
        }

        /** Listens to one step. True when the name was just said. */
        private fun waitForName(): Boolean {
            val sound = read() ?: return false
            if (speaking) {
                recent.clear()
                stream?.release()
                stream = null
                return false
            }
            remember(sound)
            // Most of the day is silence. Then the model rests, which saves battery.
            val loud = sqrt(sound.fold(0f) { sum, v -> sum + v * v } / STEP)
            noise = if (loud < noise) noise * 0.8f + loud * 0.2f else noise * 0.995f + loud * 0.005f
            quiet = if (loud > maxOf(noise * 1.5f, 0.0015f)) 0 else quiet + 1
            if (quiet > 12) {
                stream?.release()
                stream = null
                return false
            }
            val listening = stream
            val ears = listening ?: models.wake.createStream(Engine.settings.taught.joinToString("/") { "$it :1.0 #0.25" }).also { stream = it }
            if (listening == null) for (before in recent.toList().takeLast(6)) ears.acceptWaveform(before, RATE) else ears.acceptWaveform(sound, RATE)
            while (models.wake.isReady(ears)) {
                models.wake.decode(ears)
                if (models.wake.getResult(ears).keyword.isNotEmpty()) {
                    ears.release()
                    stream = null
                    return true
                }
            }
            return false
        }

        /** Collects speech until the user stops talking. Null when nobody spoke. before is sound from just before now. */
        private fun speech(before: List<FloatArray>, patience: Int): FloatArray? {
            val parts = before.toMutableList()
            var spoken = 0
            var silent = 0
            models.voice.reset()
            models.voice.clear()
            for (step in 0 until MOST) {
                val sound = read() ?: return null
                parts.add(sound)
                models.voice.acceptWaveform(sound)
                while (!models.voice.empty()) models.voice.pop()
                if (models.voice.isSpeechDetected()) { spoken++; silent = 0 } else silent++
                if (finish) break
                if (spoken == 0 && silent > patience || spoken > 0 && silent > PAUSE) break
            }
            if (cancelled || spoken == 0 && before.isEmpty()) return null
            val all = FloatArray(parts.size * STEP)
            parts.forEachIndexed { i, part -> part.copyInto(all, i * STEP) }
            return all
        }

        private fun command(called: Boolean) {
            finish = false
            cancelled = false
            tell("listening")
            // After the name it goes back a little, because the question may have started already.
            var sound = speech(if (called) recent.toList() else emptyList(), if (called) PAUSE else PATIENCE)
            var heard = write(sound, called)
            if (called && heard.isEmpty() && !cancelled) { // only the name so far, so the question is still to come
                tell("listening")
                sound = speech(emptyList(), PATIENCE)
                heard = write(sound, false)
            }
            recent.clear()
            if (heard.isNotEmpty() && !cancelled) {
                tell("waiting", heard)
                Engine.receive(page, JSONObject().put("type", "text").put("text", heard).toString())
            } else tell(if (cancelled) "waiting" else "silence")
        }

        private fun write(sound: FloatArray?, called: Boolean): String {
            if (sound == null) return ""
            tell("understanding")
            return Engine.understood(models.write(sound), called)
        }

        /** Three times "Hey Kronos" in the user's own voice. Keeps how the wake model spells each. */
        private fun learn() {
            val found = mutableListOf<String>()
            var tries = 0
            cancelled = false
            while (found.size < 3 && tries++ < 6) {
                Engine.note = "Say \"Hey Kronos\" now (${found.size + 1} of 3)."
                val sound = speech(emptyList(), PATIENCE) ?: break
                models.spell(sound)?.let { found.add(it) }
            }
            if (found.size == 3) Engine.settings.taught = (found + Engine.settings.taught).distinct().take(9)
            stream?.release()
            stream = null
            Engine.note = if (found.size == 3) "Learned. Try it: say \"Hey Kronos\"." else "I couldn't hear that well. Try again somewhere quieter."
            tell("waiting")
        }
    }

    private companion object {
        const val STEP = 1600 // a tenth of a second
        const val BEFORE = 18
        const val PAUSE = 9 // this much silence ends a message
        const val PATIENCE = 50 // and this much means nobody will speak
        const val MOST = 150
    }
}
