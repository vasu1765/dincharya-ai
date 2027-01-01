package app.dincharya.data

import java.io.IOException
import java.time.Duration
import java.util.concurrent.TimeUnit
import kotlin.coroutines.resumeWithException
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.serialization.Serializable
import okhttp3.Call
import okhttp3.Callback
import okhttp3.ConnectionPool
import okhttp3.HttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response

/** The laptop answered, but not with data. The text never holds the token, the question or the answer itself. */
class ApiError(val status: Int, val code: String? = null) : IOException("HTTP $status")

@Serializable
private class Question(val text: String)

/** The two ways to the laptop. Tests have their own. */
interface Wire {
    /** Reads `v1/path` and gives the answer as text; the store keeps it as it came. */
    suspend fun get(path: String): String

    /** Sends one question to `v1/ask`, in the body, once. It changes nothing on the laptop. */
    suspend fun ask(question: String): String
}

/** M12 adds its actions beside [get] and [ask], each with an idempotency key. */
class Api(private val base: HttpUrl, private val token: String, private val http: OkHttpClient = usualClient) : Wire {
    override suspend fun get(path: String) = send(request(path))

    override suspend fun ask(question: String) =
        send(request("ask").post(apiJson.encodeToString(Question.serializer(), Question(question)).toRequestBody("application/json".toMediaType())))

    private fun request(path: String) =
        Request.Builder().url(requireNotNull(base.resolve("v1/$path")) { "bad path" }).header("Authorization", "Bearer $token")

    private suspend fun send(request: Request.Builder): String = suspendCancellableCoroutine { waiting ->
        val call = http.newCall(request.build())
        waiting.invokeOnCancellation { call.cancel() }
        call.enqueue(object : Callback {
            override fun onFailure(call: Call, e: IOException) = waiting.resumeWithException(e)
            override fun onResponse(call: Call, response: Response) = waiting.resumeWith(runCatching { response.use(::text) })
        })
    }

    private fun text(response: Response): String {
        val body = response.body.string()
        if (response.isSuccessful) return body
        throw ApiError(response.code, runCatching { apiJson.decodeFromString(ErrorAnswer.serializer(), body).error.code }.getOrNull())
    }
}

private val usualClient by lazy(::httpClient)

/**
 * No redirects: the token goes only to the address the owner entered. No silent repetition, which a later write must not have;
 * OkHttp would also repeat a 503 that says "Retry-After: 0". Each request has its own connection: the service closes an idle
 * one after five seconds, and without repetition the next request on it would fail.
 */
fun httpClient(): OkHttpClient = OkHttpClient.Builder()
    .callTimeout(Duration.ofSeconds(10))
    .followRedirects(false)
    .followSslRedirects(false)
    .retryOnConnectionFailure(false)
    .connectionPool(ConnectionPool(0, 1, TimeUnit.SECONDS))
    .addNetworkInterceptor { it.proceed(it.request()).newBuilder().removeHeader("Retry-After").build() }
    .build()
