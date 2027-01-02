package app.dincharya.data

import android.content.Context
import android.net.ConnectivityManager
import android.net.LinkProperties
import android.net.Network
import android.net.NetworkCapabilities
import java.io.IOException
import java.net.ConnectException
import java.time.OffsetDateTime
import javax.net.ssl.SSLHandshakeException
import javax.net.ssl.SSLPeerUnverifiedException
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.callbackFlow
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.flowOf

/**
 * The way to the laptop as the last attempt found it. [trying]: one is under way after a failure. [lastGood]: when the laptop last
 * gave an answer with data; null on a phone that never had one.
 */
data class Link(val state: LinkState, val trying: Boolean = false, val lastGood: OffsetDateTime? = null)

enum class LinkState {
    /** No token on this phone. */
    NotSet,

    /** The app has just started; no answer and no failure yet. */
    Trying,
    Connected,

    /** The phone has no network. */
    PhoneOffline,

    /** The laptop is asleep or off, or Tailscale is off on one side. */
    LaptopAway,

    /** The laptop is there, but the service for the app does not run. */
    ServiceAway,

    /** Something answered without a valid certificate for this address. */
    CertificateRefused,
    TokenRefused,

    /** The service runs, its database does not. */
    DatabaseAway,

    /** The database runs, but Dincharya is not switched on in it, as after a restore. */
    NotReady;

    /** It can come back alone, so the app goes on looking while it is visible. */
    val mayReturn get() = this in listOf(PhoneOffline, LaptopAway, ServiceAway, CertificateRefused, DatabaseAway, NotReady)
}

/** What a failure says about the way. [local]: the address is this phone itself (adb reverse), which needs no network. */
fun linkOf(error: IOException, online: Boolean, local: Boolean): LinkState = when {
    error is NeverLeft -> linkOf(error.why, online, local)
    error is ApiError -> when {
        error.status == 401 -> LinkState.TokenRefused
        error.behind -> LinkState.ServiceAway
        error.code == "database_unavailable" -> LinkState.DatabaseAway
        error.code == "not_ready" -> LinkState.NotReady
        else -> LinkState.Connected                                      // it answered; this one question had another trouble
    }
    !online && !local -> LinkState.PhoneOffline
    error.any { it is SSLHandshakeException || it is SSLPeerUnverifiedException } -> LinkState.CertificateRefused
    error.any { it is ConnectException && it.message.orEmpty().contains("refused", ignoreCase = true) } -> LinkState.ServiceAway
    else -> LinkState.LaptopAway
}

/** A name can have several addresses; OkHttp throws what the last one said and hangs the others on it. */
private fun Throwable.any(what: (Throwable) -> Boolean): Boolean = what(this) || cause?.any(what) == true || suppressed.any { it.any(what) }

/** The network of the phone. Nothing is registered while nobody collects [changes], so it costs nothing in the background. */
interface PhoneNetwork {
    fun online(): Boolean

    /** Another value whenever the phone got, lost or changed its network; also below a VPN that itself stays. */
    val changes: Flow<String>
}

/** For tests: always there. */
object SteadyNetwork : PhoneNetwork {
    override fun online() = true
    override val changes = flowOf("")
}

class AndroidNetwork(context: Context) : PhoneNetwork {
    private val phone = context.getSystemService(ConnectivityManager::class.java)

    override fun online() = phone.activeNetwork?.let(phone::getNetworkCapabilities)?.run { ways().isNotEmpty() } == true

    override val changes = callbackFlow {
        var network = ""
        var ways = ""
        var addresses = ""
        fun tell() { trySend("$network $ways $addresses") }
        val callback = object : ConnectivityManager.NetworkCallback() {
            override fun onAvailable(new: Network) { network = "$new"; tell() }
            override fun onLost(old: Network) { network = ""; ways = ""; addresses = ""; tell() }
            override fun onCapabilitiesChanged(now: Network, can: NetworkCapabilities) { ways = can.ways().joinToString(); tell() }
            override fun onLinkPropertiesChanged(now: Network, link: LinkProperties) { addresses = "${link.linkAddresses}"; tell() }
        }
        phone.registerDefaultNetworkCallback(callback)
        awaitClose { phone.unregisterNetworkCallback(callback) }
    }.distinctUntilChanged()

    /** A VPN names what it runs on; alone it has no way out. */
    private fun NetworkCapabilities.ways() = listOf(
        NetworkCapabilities.TRANSPORT_WIFI, NetworkCapabilities.TRANSPORT_CELLULAR, NetworkCapabilities.TRANSPORT_ETHERNET, NetworkCapabilities.TRANSPORT_BLUETOOTH,
    ).filter(::hasTransport)
}
