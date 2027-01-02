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
class ApiError(val status: Int, val code: String? = null, val said: String? = null) : IOException("HTTP $status") {
    /** From something before the service, such as `tailscale serve`: the laptop is there, the service is not. */
    val behind get() = code == null && (status == 502 || status == 504)
}

/** No connection was made, so nothing of the request left the phone. */
class NeverLeft(val why: IOException) : IOException("no connection", why)

@Serializable
private class Question(val text: String)

/** The two ways to the laptop. Tests have their own. */
interface Wire {
    /** Reads `v1/path` and gives the answer as text; the store keeps it as it came. */
    suspend fun get(path: String): String

    /** Sends one question to `v1/ask`, in the body, once. It changes nothing on the laptop. */
    suspend fun ask(question: String): String

    /** Hands one action to `v1/actions`, once. */
    suspend fun act(action: Action): String
}

class Api(private val base: HttpUrl, private val token: String, private val http: OkHttpClient = usualClient) : Wire {
    override suspend fun get(path: String) = send(request(path))

    override suspend fun ask(question: String) = post("ask", apiJson.encodeToString(Question.serializer(), Question(question)))

    override suspend fun act(action: Action) = post("actions", apiJson.encodeToString(Action.serializer(), action))

    private suspend fun post(path: String, body: String) = send(request(path).post(body.toRequestBody("application/json".toMediaType())))

    private fun request(path: String) =
        Request.Builder().url(requireNotNull(base.resolve("v1/$path")) { "bad path" }).header("Authorization", "Bearer $token")

    private suspend fun send(request: Request.Builder): String = suspendCancellableCoroutine { waiting ->
        val left = Left()
        val call = http.newCall(request.tag(Left::class.java, left).build())
        waiting.invokeOnCancellation { call.cancel() }
        call.enqueue(object : Callback {
            override fun onFailure(call: Call, e: IOException) = waiting.resumeWithException(if (left.yes) e else NeverLeft(e))
            override fun onResponse(call: Call, response: Response) = waiting.resumeWith(runCatching { response.use(::text) })
        })
    }

    private fun text(response: Response): String {
        val body = response.body.string()
        if (response.isSuccessful) return body
        val error = runCatching { apiJson.decodeFromString(ErrorAnswer.serializer(), body).error }.getOrNull()
        throw ApiError(response.code, error?.code, error?.message)
    }
}

/** A network interceptor runs only when there is a connection. */
private class Left { @Volatile var yes = false }

private val usualClient by lazy(::httpClient)

/**
 * No redirects: the token goes only to the address the owner entered. No silent repetition, which a later write must not have;
 * OkHttp would also repeat a 503 that says "Retry-After: 0". Each request has its own connection: the service closes an idle
 * one after five seconds, and without repetition the next request on it would fail.
 */
fun httpClient(): OkHttpClient = OkHttpClient.Builder()
    .callTimeout(Duration.ofSeconds(10))
    .connectTimeout(Duration.ofSeconds(5))
    .followRedirects(false)
    .followSslRedirects(false)
    .retryOnConnectionFailure(false)
    .connectionPool(ConnectionPool(0, 1, TimeUnit.SECONDS))
    .addNetworkInterceptor { it.request().tag(Left::class.java)?.yes = true; it.proceed(it.request()).newBuilder().removeHeader("Retry-After").build() }
    .build()
