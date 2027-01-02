package app.dincharya.data

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import java.security.GeneralSecurityException
import java.security.KeyStore
import java.util.Base64
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull

/** No data class: its text would hold the token. */
class Connection(val address: HttpUrl, val token: String)

/**
 * The address that the owner typed, or null. Plain HTTP goes only to this phone itself, where `adb reverse` leads to the laptop,
 * and only if the build permits it ([plainAllowed]; the debug app does). Everything else needs https.
 */
fun laptopAddress(typed: String, plainAllowed: (String) -> Boolean): HttpUrl? {
    val text = typed.trim()
    val url = (if ("://" in text) text else "http://$text").toHttpUrlOrNull() ?: return null
    val onlyAddress = url.username.isEmpty() && url.password.isEmpty() && url.encodedPath == "/" && url.query == null && url.fragment == null
    return url.takeIf { onlyAddress && (url.isHttps || url.host == "127.0.0.1" && plainAllowed(url.host)) }
}

/** What an HTTP header can carry. */
fun isToken(text: String) = text.isNotEmpty() && text.all { it in '!'..'~' }

/** Address and token on this phone. The token is encrypted with a key that never leaves the Android Keystore. */
class ConnectionStore(context: Context, file: String = "connection", private val key: () -> SecretKey = ::keystoreKey) {
    private val saved = context.getSharedPreferences(file, Context.MODE_PRIVATE)

    fun address(): String = saved.getString("address", null) ?: USUAL_ADDRESS

    /** Null also when the key is gone: then the owner enters the token again. */
    fun token(): String? = try {
        saved.getString("token", null)?.let(::decrypt)
    } catch (_: GeneralSecurityException) {
        null
    } catch (_: RuntimeException) {
        null
    }

    fun save(address: String, token: String) = write(address, encrypt(token))

    fun forgetToken() = write(address(), null)

    private fun write(address: String, token: String?) =
        check(saved.edit().putString("address", address).putString("token", token).commit()) { "the connection was not saved" }

    private fun encrypt(text: String): String {
        val cipher = Cipher.getInstance(AES).apply { init(Cipher.ENCRYPT_MODE, key()) }
        return Base64.getEncoder().encodeToString(cipher.iv + cipher.doFinal(text.toByteArray()))
    }

    private fun decrypt(text: String): String {
        val bytes = Base64.getDecoder().decode(text)
        val cipher = Cipher.getInstance(AES).apply { init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, bytes, 0, IV)) }
        return String(cipher.doFinal(bytes, IV, bytes.size - IV))
    }
}

private const val AES = "AES/GCM/NoPadding"
private const val IV = 12

private fun keystoreKey(): SecretKey {
    val keys = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
    (keys.getKey("connection", null) as? SecretKey)?.let { return it }
    return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").run {
        init(
            KeyGenParameterSpec.Builder("connection", KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build(),
        )
        generateKey()
    }
}
