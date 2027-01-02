package app.dincharya.data

import android.net.Uri

/** What `personal-api.py pair` shows as a picture: `dincharya://connect?address=https://…&token=…`. No data class: its text would hold the token. */
class Pairing(val address: String, val token: String)

/** Null for anything else. Whether the app may use the address is decided by [Connections.test]. */
fun pairingOf(link: String?): Pairing? {
    val uri = link?.let(Uri::parse)?.takeIf { it.isHierarchical && it.host == "connect" } ?: return null
    val address = uri.getQueryParameter("address").orEmpty()
    val token = uri.getQueryParameter("token").orEmpty()
    return if (address.isNotEmpty() && token.length >= 20 && isToken(token)) Pairing(address, token) else null
}
