package app.kronos

import android.content.Context
import android.os.Bundle
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import android.speech.tts.Voice
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.Locale
import java.util.concurrent.CompletableFuture
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.TimeUnit

/** Turns text into sound with the phone's own voice. The page plays it, so the character's mouth can follow. */
class Speaker(private val context: Context) {
    private val ready = CompletableFuture<Boolean>()
    private val waiting = ConcurrentHashMap<String, CompletableFuture<Boolean>>()
    private val tts = TextToSpeech(context) { ready.complete(it == TextToSpeech.SUCCESS) }
    private var prepared = false
    private val voices = HashMap<String, Voice?>() // for each speaker, or null for the phone's usual voice
    private var count = 0

    private fun prepare() {
        check(ready.get(15, TimeUnit.SECONDS)) { "This phone has no text-to-speech." }
        if (prepared) return
        prepared = true
        tts.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
            override fun onStart(id: String) {}
            override fun onDone(id: String) { waiting.remove(id)?.complete(true) }
            @Deprecated("Deprecated in Java") override fun onError(id: String) { waiting.remove(id)?.complete(false) }
            override fun onError(id: String, code: Int) { waiting.remove(id)?.complete(false) }
        })
        val here = runCatching { tts.voices.orEmpty() }.getOrDefault(emptySet()).filter { installed(it) }
        fun first(names: List<String>, not: Voice? = null) = names.firstNotNullOfOrNull { name -> here.find { it.name.contains(name) && it.name != not?.name } }
        if (tts.voice?.locale?.language != "en") tts.language = Locale.US
        usual = tts.voice
        voices[Ears.KRONOS] = first(MEN)
        voices[Ears.APPOLO] = first(WOMEN)
        voices[LOW] = first(MEN.drop(3) + MEN, voices[Ears.KRONOS])
    }
    private var usual: Voice? = null

    /** Each has his own voice. On a phone with only one, the pitch keeps them apart. */
    private fun become(who: String) {
        val own = voices[who]
        (own ?: usual)?.let { tts.voice = it }
        tts.setPitch(if (who == Ears.KRONOS) (if (own != null) 0.95f else 0.8f) else if (who == LOW) (if (own != null) 1f else 0.92f) else if (own != null) 1.04f else 1.2f)
        tts.setSpeechRate(if (who == Ears.KRONOS) 1f else 1.04f)
    }

    private fun installed(voice: Voice) = !voice.isNetworkConnectionRequired && TextToSpeech.Engine.KEY_FEATURE_NOT_INSTALLED !in voice.features

    /** 16-bit mono sound at 24 kHz. Takes a moment, so never call it from the main thread. */
    @Synchronized
    fun speak(text: String, who: String): ByteArray {
        prepare()
        become(who)
        val id = "kronos${count++}"
        val file = File(context.cacheDir, "$id.wav")
        val done = CompletableFuture<Boolean>().also { waiting[id] = it }
        try {
            check(tts.synthesizeToFile(text, Bundle(), file, id) == TextToSpeech.SUCCESS && done.get(20, TimeUnit.SECONDS)) { "The phone's voice failed." }
            return toPage(file.readBytes())
        } finally {
            waiting.remove(id)
            file.delete()
        }
    }

    companion object {
        private const val RATE = 24000
        private const val LOW = "appolo-low"

        /** Google's offline male voices, by their internal names. */
        private val MEN = listOf("en-us-x-iom", "en-us-x-tpd", "en-us-x-iol", "en-gb-x-rjs", "en-gb-x-gbd", "en-in-x-end", "en-in-x-ene", "en-au-x-aub")
        private val WOMEN = listOf("en-us-x-tpf", "en-us-x-sfg", "en-us-x-iob", "en-us-x-iog", "en-gb-x-gba", "en-gb-x-gbc", "en-in-x-ena", "en-in-x-enc", "en-au-x-aua")

        fun toPage(wav: ByteArray): ByteArray {
            val data = ByteBuffer.wrap(wav).order(ByteOrder.LITTLE_ENDIAN)
            var at = 12
            var rate = RATE
            var channels = 1
            while (at + 8 <= wav.size) {
                val name = String(wav, at, 4, Charsets.US_ASCII)
                val size = data.getInt(at + 4)
                if (name == "fmt ") {
                    channels = data.getShort(at + 10).toInt()
                    rate = data.getInt(at + 12)
                }
                if (name == "data") {
                    val from = at + 8
                    val frames = (if (size <= 0) wav.size - from else minOf(size, wav.size - from)) / (2 * channels)
                    val out = ByteBuffer.allocate((frames.toLong() * RATE / rate).toInt() * 2).order(ByteOrder.LITTLE_ENDIAN)
                    fun sample(i: Int) = data.getShort(from + minOf(i, frames - 1) * 2 * channels).toInt()
                    for (i in 0 until out.capacity() / 2) {
                        val place = i.toDouble() * rate / RATE
                        val left = place.toInt()
                        out.putShort((sample(left) + (sample(left + 1) - sample(left)) * (place - left)).toInt().toShort())
                    }
                    return out.array()
                }
                at += 8 + size + (size and 1)
            }
            return ByteArray(0)
        }
    }
}
