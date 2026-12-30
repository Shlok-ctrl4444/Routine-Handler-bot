package app.kronos

import android.content.res.AssetManager
import com.k2fsa.sherpa.onnx.KeywordSpotter
import com.k2fsa.sherpa.onnx.KeywordSpotterConfig
import com.k2fsa.sherpa.onnx.OfflineModelConfig
import com.k2fsa.sherpa.onnx.OfflineMoonshineModelConfig
import com.k2fsa.sherpa.onnx.OfflineRecognizer
import com.k2fsa.sherpa.onnx.OfflineRecognizerConfig
import com.k2fsa.sherpa.onnx.OnlineModelConfig
import com.k2fsa.sherpa.onnx.OnlineRecognizer
import com.k2fsa.sherpa.onnx.OnlineRecognizerConfig
import com.k2fsa.sherpa.onnx.OnlineStream
import com.k2fsa.sherpa.onnx.OnlineTransducerModelConfig
import com.k2fsa.sherpa.onnx.SileroVadModelConfig
import com.k2fsa.sherpa.onnx.Vad
import com.k2fsa.sherpa.onnx.VadModelConfig

const val RATE = 16000

/** The three speech models. They come with the app and run on the phone. */
class Models(private val assets: AssetManager) {
    private val small = OnlineModelConfig(
        transducer = OnlineTransducerModelConfig(encoder = "wake/encoder.onnx", decoder = "wake/decoder.onnx", joiner = "wake/joiner.onnx"),
        tokens = "wake/tokens.txt", numThreads = 1, modelType = "zipformer2",
    )

    /** Notices "Hey Kronos" and "Hey Appolo", and says which. Small enough to run all day. */
    val wake by lazy { KeywordSpotter(assets, KeywordSpotterConfig(modelConfig = small, keywordsFile = "wake/keywords.txt", keywordsScore = 1f, keywordsThreshold = 0.25f)) }

    /** Tells speech from silence. */
    val voice by lazy {
        Vad(assets, VadModelConfig(SileroVadModelConfig(model = "wake/voice.onnx", threshold = 0.5f, minSilenceDuration = 0.25f, minSpeechDuration = 0.1f, windowSize = 512), sampleRate = RATE, numThreads = 1))
    }

    /** Writes down what was said. */
    private val hear by lazy {
        OfflineRecognizer(
            assets, OfflineRecognizerConfig(
                modelConfig = OfflineModelConfig(moonshine = OfflineMoonshineModelConfig(encoder = "hear/encoder.ort", mergedDecoder = "hear/decoder.ort"), tokens = "hear/tokens.txt", numThreads = 4)
            )
        )
    }

    fun write(sound: FloatArray): String {
        val stream = hear.createStream()
        try {
            stream.acceptWaveform(sound, RATE)
            hear.decode(stream)
            return hear.getResult(stream).text.trim()
        } finally {
            stream.release()
        }
    }

    /** Loads it before it is needed, because the first use takes a second or more. */
    fun warmUp() { write(FloatArray(RATE)) }

    /** How the wake model spells some speech, in the form of keywords.txt, or null when that can't be a wake phrase. */
    fun spell(sound: FloatArray): String? {
        val writer = OnlineRecognizer(assets, OnlineRecognizerConfig(modelConfig = small, enableEndpoint = false))
        val stream: OnlineStream = writer.createStream()
        try {
            stream.acceptWaveform(FloatArray(RATE / 2) + sound + FloatArray(RATE), RATE)
            stream.inputFinished()
            while (writer.isReady(stream)) writer.decode(stream)
            val pieces = writer.getResult(stream).tokens.map { it.replace(' ', '▁').trim() }.filter { it.isNotEmpty() }
            return pieces.joinToString(" ").takeIf { pieces.size in 4..9 }
        } finally {
            stream.release()
            writer.release()
        }
    }
}
