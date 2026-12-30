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
 * The only thing that uses the microphone. It waits for "Hey Kronos" or "Hey Appolo", then writes down what follows.
 * One small model listens for both names, so the second costs no battery. One stream of sound does it all, so "Hey Kronos, what's next?" works in one breath.
 * Sound is never saved.
 */
class Ears(private val context: Context) {
    private enum class Mode { WAIT, COMMAND, TEACH }

    private val models = Models(context.assets)
    private val cpu = context.getSystemService(PowerManager::class.java).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "kronos:listening")
    private var thread: Thread? = null

    /** Set while the background service runs. Called on the listening thread with the name that was heard; false means it shouldn't answer now. */
    @Volatile var onCalled: ((String) -> Boolean)? = null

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

    fun startWaiting(called: (String) -> Boolean) {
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

    @Volatile private var pupil = KRONOS

    /** who is the name to learn. */
    fun teach(who: String) {
        pupil = who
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
                    Mode.COMMAND -> { wanted = null; command(null) }
                    Mode.TEACH -> { wanted = null; learn(pupil) }
                    else -> {
                        val called = onCalled ?: break
                        val who = waitForName()
                        if (who != null && called(who)) {
                            page = Engine.POPUP.takeIf { !MainActivity.visible } ?: Engine.MAIN
                            Engine.receive(page, JSONObject().put("type", "companion").put("who", who).toString())
                            command(who)
                        }
                    }
                }
            }
            stream?.release()
            tell("off")
        }

        /** Listens to one step. Returns whose name was just said, or null. */
        private fun waitForName(): String? {
            val sound = read() ?: return null
            if (speaking) {
                recent.clear()
                stream?.release()
                stream = null
                return null
            }
            remember(sound)
            // Most of the day is silence. Then the model rests, which saves battery.
            val loud = sqrt(sound.fold(0f) { sum, v -> sum + v * v } / STEP)
            noise = if (loud < noise) noise * 0.8f + loud * 0.2f else noise * 0.995f + loud * 0.005f
            quiet = if (loud > maxOf(noise * 1.5f, 0.0015f)) 0 else quiet + 1
            if (quiet > 12) {
                stream?.release()
                stream = null
                return null
            }
            val listening = stream
            val ears = listening ?: models.wake.createStream(taught()).also { stream = it }
            if (listening == null) for (before in recent.toList().takeLast(6)) ears.acceptWaveform(before, RATE) else ears.acceptWaveform(sound, RATE)
            while (models.wake.isReady(ears)) {
                models.wake.decode(ears)
                val heard = models.wake.getResult(ears).keyword
                if (heard.isNotEmpty()) {
                    ears.release()
                    stream = null
                    return if (heard.contains(APPOLO)) APPOLO else KRONOS
                }
            }
            return null
        }

        /** The user's own ways to say each name, in the form of keywords.txt. */
        private fun taught() = listOf(KRONOS, APPOLO).flatMap { who -> Engine.settings.taught(who).map { "$it :1.0 #0.25 @$who" } }.joinToString("/")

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

        /** who was called by name just now, or null when the button was pressed. */
        private fun command(who: String?) {
            val called = who != null
            finish = false
            cancelled = false
            tell("listening")
            // After the name it goes back a little, because the question may have started already.
            var sound = speech(if (called) recent.toList() else emptyList(), if (called) PAUSE else PATIENCE)
            var heard = write(sound, who)
            if (called && heard.isEmpty() && !cancelled) { // only the name so far, so the question is still to come
                tell("listening")
                sound = speech(emptyList(), PATIENCE)
                heard = write(sound, null)
            }
            recent.clear()
            if (heard.isNotEmpty() && !cancelled) {
                tell("waiting", heard)
                Engine.receive(page, JSONObject().put("type", "text").put("text", heard).toString())
            } else tell(if (cancelled) "waiting" else "silence")
        }

        private fun write(sound: FloatArray?, called: String?): String {
            if (sound == null) return ""
            tell("understanding")
            return Engine.understood(models.write(sound), called ?: "")
        }

        /** Three times "Hey Kronos" or "Hey Appolo" in the user's own voice. Keeps how the wake model spells each. */
        private fun learn(who: String) {
            val name = "\"Hey ${if (who == APPOLO) "Appolo" else "Kronos"}\""
            val found = mutableListOf<String>()
            var tries = 0
            cancelled = false
            while (found.size < 3 && tries++ < 6) {
                Engine.note = "Say $name now (${found.size + 1} of 3)."
                val sound = speech(emptyList(), PATIENCE) ?: break
                models.spell(sound)?.let { found.add(it) }
            }
            // The same spelling can't mean both, so a way to say one name is never kept for the other.
            val others = Engine.settings.taught(if (who == APPOLO) KRONOS else APPOLO)
            val new = found.filter { it !in others }
            val learned = found.size == 3 && new.isNotEmpty()
            if (learned) Engine.settings.teach(who, (new + Engine.settings.taught(who)).distinct().take(9))
            stream?.release()
            stream = null
            Engine.note = if (learned) "Learned. Try it: say $name." else "I couldn't hear that well. Try again somewhere quieter."
            tell("waiting")
        }
    }

    companion object {
        const val KRONOS = "kronos"
        const val APPOLO = "appolo"
        private const val STEP = 1600 // a tenth of a second
        private const val BEFORE = 18
        private const val PAUSE = 9 // this much silence ends a message
        private const val PATIENCE = 50 // and this much means nobody will speak
        private const val MOST = 150
    }
}
