package app.dincharya.data

import java.io.IOException
import java.time.Duration
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runInterruptible
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import okhttp3.HttpUrl
import okhttp3.OkHttpClient
import okhttp3.Request

/** New fields may appear in v1; the app ignores what it does not know. */
val apiJson = Json { ignoreUnknownKeys = true }

/** The envelope around every answer of /v1. */
@Serializable
data class Answer<T>(val as_of: String, val today: String, val data: T)

/** The laptop answered, but not with data. The text never holds the token or the answer itself. */
class ApiError(val status: Int) : IOException("HTTP $status")

/** Reads only: this class has no other method than GET. */
class Api(private val base: HttpUrl, private val token: String, private val http: OkHttpClient = httpClient()) {
    /** The answer of `v1/path` as text. Parse it with [apiJson]; the store keeps it as it came. */
    suspend fun get(path: String): String = runInterruptible(Dispatchers.IO) {
        val url = requireNotNull(base.resolve("v1/$path")) { "bad path" }
        val request = Request.Builder().url(url).header("Authorization", "Bearer $token").build()
        http.newCall(request).execute().use {
            if (!it.isSuccessful) throw ApiError(it.code)
            it.body.string()
        }
    }
}

/** No redirects: the token goes only to the address the owner entered. No silent repetition, which a later write must not have. */
fun httpClient(): OkHttpClient = OkHttpClient.Builder()
    .callTimeout(Duration.ofSeconds(10))
    .followRedirects(false)
    .followSslRedirects(false)
    .retryOnConnectionFailure(false)
    .build()
