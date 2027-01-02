# M12 package C: how the app reaches the laptop

Sources were read on 2 January 2027. "Not tried" means exactly that: nothing was installed and no account was opened.

## 1. Recommendation

**Tailscale on the Windows laptop and on the phone, with `tailscale serve` in front of the service.** The service stays on `127.0.0.1:8787`; no port is opened on the laptop or the router, and no firewall rule is needed.
It is the only one of the three that works at home and away with one address, and a change of Wi-Fi or of the laptop's address does not matter.
**Fallback:** direct on the home network with a pinned certificate (section 3). It needs no account, but works only at home and asks for more Windows settings.

Two questions for the owner decide it: is there already a VPN on the phone (only one can run at a time), and is a free account at an outside company acceptable?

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
- The TLS listener of the service is **not built**. It is about half a day's small change in `personal-api.py` and `api-compose.yaml`, only if this choice is made. The app side (pinned certificate) is built and tested.

## 4. Steps of the owner for Tailscale (about 20 minutes)

The lead gives these steps again when the app is ready; nothing is to be done before.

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

## 5. What is the same for every choice

See section 7 for the contract. ADB stays a development tool.
