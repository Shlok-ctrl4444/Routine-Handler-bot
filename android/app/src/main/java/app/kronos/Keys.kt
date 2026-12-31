package app.kronos

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/** Keeps the keys for cloud chat, the Sarvam voice and QUANT encrypted. What encrypts them stays inside Android's Keystore. */
class Keys(context: Context) {
    private val saved = context.getSharedPreferences("keys", Context.MODE_PRIVATE)

    private fun secret(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(NAME, null) as SecretKey?)?.let { return it }
        val maker = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        maker.init(
            KeyGenParameterSpec.Builder(NAME, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build()
        )
        return maker.generateKey()
    }

    fun get(name: String): String {
        val (start, text) = saved.getString(name, null)?.split(":")?.map { Base64.decode(it, Base64.NO_WRAP) } ?: return ""
        val cipher = Cipher.getInstance(KIND).apply { init(Cipher.DECRYPT_MODE, secret(), GCMParameterSpec(128, start)) }
        return String(cipher.doFinal(text))
    }

    fun put(name: String, key: String) {
        if (key.isEmpty()) return saved.edit().remove(name).apply()
        val cipher = Cipher.getInstance(KIND).apply { init(Cipher.ENCRYPT_MODE, secret()) }
        val parts = listOf(cipher.iv, cipher.doFinal(key.toByteArray())).joinToString(":") { Base64.encodeToString(it, Base64.NO_WRAP) }
        saved.edit().putString(name, parts).apply()
    }

    private companion object {
        const val NAME = "cloud"
        const val KIND = "AES/GCM/NoPadding"
    }
}
