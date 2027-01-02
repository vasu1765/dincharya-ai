# M12 package C: how the app reaches the laptop

Sources were read on 2 January 2027. "Not tried" means exactly that: nothing was installed and no account was opened.

## 1. Decision (owner, 2 January 2027)

**Tailscale on the Windows laptop and on the phone, with `tailscale serve` in front of the service.** The service stays on `127.0.0.1:8787`; no port is opened on the laptop or the router, and no firewall rule is needed.
It is the only one of the three that works at home and away with one address, and a change of Wi-Fi or of the laptop's address does not matter.
**Fallback, not built:** direct on the home network with a pinned certificate (section 3). It needs no account, but works only at home and asks for more Windows settings.
The owner uses no other VPN on the phone, and accepts the account and the public neutral name.

## 2. Comparison

| | (a) Direct, home network | (b) Tailscale | (c) Plain WireGuard |
| --- | --- | --- | --- |
| Without ADB | yes | yes | yes |
| After screen lock, other Wi-Fi, mobile data | home Wi-Fi only | yes, by itself | yes, if the router can be reached |
| Laptop gets another address | found again by its name (not tried) or a fixed address in the router | does not matter | fixed address in the router and a name for the home address |
| After a phone restart | yes | with Android's "Always-on VPN"; after the first unlock ([issue 10013](https://github.com/tailscale/tailscale/issues/10013)) | with "Always-on VPN" |
| After a laptop restart | after the owner signs in to Windows, because Docker starts then. The same for all three | the same; the link itself is earlier with [Run unattended](https://tailscale.com/kb/1088/run-unattended) | the same |
| Away from home | no | yes | only with an open UDP port on the router, and not if the provider shares one address between customers |
| Open to others | the port is open to every device on the home network; the token and TLS protect it | no port. Only the owner's own devices ([Serve](https://tailscale.com/docs/reference/tailscale-cli/serve)). Public access is another command, [Funnel, off by default](https://tailscale.com/docs/features/tailscale-funnel) | one UDP port on the internet; it does not answer strangers |
| Becomes public | nothing | the name of the laptop with its `ts.net` name, in the [certificate ledger](https://tailscale.com/docs/how-to/set-up-https-certificates). So give it a neutral name first | the home address, if a dynamic name is used |
| Certificate | our own, pinned at pairing | a normal one from Let's Encrypt, made by Serve | none needed inside the tunnel, but the app demands https: ours, pinned |
| Account, cost | none, 0 | sign-in with Google, Microsoft, Apple or GitHub; [Personal plan, $0, up to 6 users, own devices unlimited, non-commercial](https://tailscale.com/pricing) | none, 0; maybe a dynamic name |
| Another VPN on the phone | no conflict | [only one at a time](https://tailscale.com/kb/1105/other-vpns) | only one at a time |
| Home without internet | works | an existing connection goes on ([what happens](https://tailscale.com/kb/1091/what-happens-if-the-coordination-server-is-down)). If the laptop restarts meanwhile, its newer versions start from a [saved map](https://tailscale.com/blog/netmap-caching); the phone's may not. Not tried | works |
| Battery | nothing extra | a little: the VPN stays on. No official figure found; measured in the trial (section 6) | a little |
| Laptop asleep | not reached | not reached | not reached |
| Owner's effort | about 25 min, as administrator | about 20 min, administrator once for the installer | about 60 min, administrator and router |

**A sleeping or switched-off laptop** is reached by none of them. The app then shows the saved answers with their time. Reminders in that time are the work of package N.

## 3. The fallback in detail

- Docker would publish the service on the laptop's own address as well; today it is only on `127.0.0.1` ([Docker](https://docs.docker.com/engine/network/port-publishing/)). Microsoft's `netsh portproxy` and mirrored networking for [WSL](https://learn.microsoft.com/en-us/windows/wsl/networking) are not needed, because Docker Desktop listens on the Windows side.
- The Windows firewall needs one rule: TCP, one port, **private networks only**. Measured: the present Wi-Fi is marked "Public" in Windows, so the owner would first set the home network to "Private".
- Finding the laptop: a fixed address in the router is the simplest. Discovery by mDNS cannot be announced from Docker or WSL (their network passes no multicast), so a Windows program would have to do it.
- Android 17 asks for a [local network permission](https://developer.android.com/privacy-and-security/local-network-permission) once an app targets API 37. We target 36, so not yet.
- Neither the TLS listener of the service nor the pinned certificate in the app is built. Both would come only if Tailscale is given up.

## 4. Steps of the owner for Tailscale (about 20 minutes)

Steps 1 to 7 come first, step 8 with the installation of M12-A.

| | Step | Minutes |
| --- | --- | --- |
| 1 | Laptop: download Tailscale for Windows from `tailscale.com/download`, install it (Windows asks for the administrator), sign in. Use an account with two-step sign-in: who holds it reaches the laptop | 5 |
| 2 | Laptop: right-click the Tailscale icon, Preferences, **Run unattended** | 1 |
| 3 | Browser, `login.tailscale.com`, **Machines**: rename the laptop to something neutral such as `home-one`. In its menu choose **Disable key expiry**; otherwise it [stops after 180 days](https://tailscale.com/kb/1028/key-expiry) | 2 |
| 4 | The same page, **DNS**: MagicDNS on, then **Enable HTTPS** | 1 |
| 5 | PowerShell: `tailscale serve --bg 8787`. It shows the address `https://home-one.….ts.net`. `--bg` keeps it after a restart. Never type `funnel` | 2 |
| 6 | Phone: install Tailscale from the Play Store, sign in with the same account, allow the VPN. In **Machines**, disable its key expiry too | 4 |
| 7 | Phone: Settings, Network, VPN, gear beside Tailscale: **Always-on VPN** on, "Block connections without VPN" **off**. Battery use of Tailscale: **unrestricted** | 2 |
| 8 | Ubuntu: `personal-api.py pair https://home-one.….ts.net`, then scan the picture with the phone's camera and press **Connect** in Dincharya | 2 |
| 9 | Check: switch Wi-Fi off on the phone, open Dincharya, pull down | 1 |

**Undo:** `tailscale serve reset`, uninstall Tailscale on both, delete the account. Dincharya's data is untouched. The way over the cable (`connect.py`) still works.

## 5. What was built

| Part | Decision |
| --- | --- |
| Address | Any `https` address with an ordinary certificate; plain HTTP only to `127.0.0.1` (the cable), as before. A certificate that nobody vouches for is refused before the token goes out |
| Pairing | `personal-api.py pair https://NAME.ts.net` asks the service at that address through Windows, and only if it answers makes a new token and shows link and token as a picture in the terminal. The phone's own camera opens the link, so the app needs no camera permission. The app asks, tests, and only then replaces the former connection. Later `pair` alone is enough |
| The link | `dincharya://connect?address=…&token=…`. The lab app has `dincharya-lab://`, so one never opens the other |
| State | `AppData.connections.link`: `Link(state, trying, lastGood)`, see `data/Link.kt` |
| Looking for the laptop | Only while a screen is open: after 1, 2, 5, 10, 20, 40 and then each 60 s with **one** small question, at once after a change of the network, and then every open screen asks again. While all is well, screens ask every 2 minutes. In the background nothing runs and no listener is registered |
| Calls without a screen | `AppData.calls`, see `data/Calls.kt`: one call is one request; a lost answer is `Unknown`, never a second action |
| Service | Unchanged: it listens on `127.0.0.1` only. `tailscale serve` stays when the service is stopped by disable, renew, upgrade or maintenance, and answers 502; the app shows "service does not run" and comes back alone |

| State | Found by |
| --- | --- |
| `PhoneOffline` | The attempt failed and the phone has no network |
| `LaptopAway` | No way, no name or no answer: asleep, off, or Tailscale off on one side |
| `ServiceAway` | HTTP 502 or 504 without our own error, or "connection refused" |
| `CertificateRefused`, `TokenRefused` | The TLS check, HTTP 401. A refused token is not tried again and again |
| `DatabaseAway`, `NotReady` | The service's own words |

## 6. Two apps on the phone

| | Personal | Lab |
| --- | --- | --- |
| Id, name | `app.dincharya.dev`, "Dincharya dev" | `app.dincharya.test`, "Dincharya LAB", red icon |
| Gradle | `debug`, `build.py personal` | `lab`, `build.py apk`, `test-apk`, `unit` |
| Scripts | only `install.py --personal` (updates, keeps data), and `connect.py` for the cable | all others; they refuse the personal id, and no adb command may name it |

## 7. Trial

`longrun.py run --hours 8 --address-file FILE` and `longrun.py cases --address-file FILE`. The service there is a small one with the invented examples on port 8788, so it needs no lock for hours. For it the owner adds a second entrance, removed after the trial:
`tailscale serve --bg --https=8443 http://127.0.0.1:8788`, later `tailscale serve --https=8443 off`.
The lab app wakes itself every 15 minutes, also in Doze, and asks once with the limit of a reminder's receipt (2.5 s). Its lines hold times, kinds of network, states and battery, and never an address, a token or content.
Results are in the report of the package until the trial is done.
