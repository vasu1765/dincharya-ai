# M11 Android toolchain

State 1 January 2027. Nothing is installed yet. "Measured" means tried on this laptop today; "estimate" means not tried.

## 1. Decision

| Question | Decision |
| --- | --- |
| Where are builds made? | On Windows, from the command line |
| Where is the code edited? | Only in the WSL checkout. `build.py` copies the committed `android/` folder to Windows; nobody edits that copy |
| Administrator rights | Not needed for the tools. Possibly for a USB driver of the phone maker; wireless debugging avoids it |
| Android Studio, emulator | Not in M11. See section 8 |

## 2. Versions

These fit together by their own compatibility tables. They have not been built together yet: that is the first step of package A1.

| Part | Version | Read on |
| --- | --- | --- |
| Android Gradle plugin | **9.4.1** | [AGP 9.4](https://developer.android.com/build/releases/agp-9-4-0-release-notes): Gradle 9.6.0 or later, JDK 17 or later, build-tools 36.0.0, API up to 37. 9.4.1 is the last 9.4 in [Google's Maven list](https://dl.google.com/dl/android/maven2/com/android/tools/build/gradle/maven-metadata.xml) |
| Gradle | **9.6.1** | [Releases](https://gradle.org/releases/). SHA-256 of the `bin` file `9c0f7faeeb306cb14e4279a3e084ca6b596894089a0638e68a07c945a32c9e14` |
| Kotlin and its Compose plugin | **2.5.0** | [Kotlin releases](https://kotlinlang.org/docs/releases.html); [compatibility](https://kotlinlang.org/docs/gradle-configure-project.html): Gradle 8.14 to 9.8.1, AGP 8.8.2 to 9.4.1 |
| Compose BOM | **2026.12.00** (ui 1.13.1, material3 1.5.0) | [BOM list](https://developer.android.com/develop/ui/compose/bom/bom-mapping) and its published file |
| JDK | **Temurin 21.0.13.1+2** | [Adoptium](https://github.com/adoptium/temurin21-binaries/releases/tag/jdk-21.0.13.1%2B2). Not 17: Robolectric demands 21 for API 36 and later ([source](https://github.com/robolectric/robolectric/blob/robolectric-4.18.1/robolectric/src/main/java/org/robolectric/plugins/DefaultSdkProvider.java)) |
| Command-line tools | **24.0** | [Studio page](https://developer.android.com/studio) and Google's package list |
| Platform, build-tools, platform-tools | **android-37.0 r2, 36.0.0, 37.0.3** | Google's package list (`repository2-4.xml`) |
| Robolectric, Roborazzi | **4.18.1, 1.85.0** | [Robolectric](https://github.com/robolectric/robolectric/releases), [Roborazzi](https://github.com/takahirom/roborazzi/releases); the open question is in [TESTS](TESTS.md#4-screenshots) |
| KSP, only if Room is chosen | **2.3.16** | Maven Central; since 2.3.0 not tied to one Kotlin version ([AGP 9.6 notes](https://developer.android.com/build/releases/agp-9-6-0-release-notes)) |

**Why not the newest?** AGP 9.5.3 is stable, but Kotlin 2.5.0 states support only up to AGP 9.4.1 and Gradle 9.8.1. AGP 9.6, which brings Kotlin 2.5.0 itself, is still a release candidate. Move to it in one step when it is stable.

**SDK levels.** `compileSdk 37`: the Compose, Navigation and Core libraries of this set demand it. `targetSdk 36`. `minSdk 26`: the libraries demand 24, and from 26 on `java.time` and notification channels exist without extra work.
If the owner's phone is older, only 24 or 25 would still be possible. [DESIGN](DESIGN.md) has the last word.

**AGP 9 includes Kotlin.** Do not apply `org.jetbrains.kotlin.android`. Declaring `org.jetbrains.kotlin.plugin.compose` 2.5.0 in the top build file lifts the built-in Kotlin to 2.5.0 ([guide](https://developer.android.com/build/migrate-to-built-in-kotlin)).

## 3. Size

| Part | Download | On disk |
| --- | --- | --- |
| JDK | 205 MB | 344 MB |
| Command-line tools | 148 MB | 170 MB |
| Platform 37.0 | 67 MB | 124 MB |
| Build-tools | 58 MB | 143 MB |
| Platform-tools | 8 MB | 17 MB |
| Gradle, at the first build | 140 MB | 156 MB |
| **Sum** | **626 MB** | **954 MB** |
| Robolectric's Android 16 file, at the first test | 220 MB | 220 MB |
| Libraries and build results | 1 GB (estimate) | 3 GB (estimate) |

Keep 10 GB free; 213 GB are free. Everything except one key folder (section 9) is in `%LOCALAPPDATA%\dincharya-android`:

| Folder | Content |
| --- | --- |
| `jdk`, `sdk`, `gradle-home` | tools, and everything Gradle downloads |
| `user-home` | the debug signing key |
| `src`, `out` | the copy that is built, and build logs |

## 4. Installation by the owner (about 15 minutes)

One command in the Ubuntu terminal. It downloads Java and Google's command-line tools, compares them with the publishers' checksums, and shows Google's Android SDK licence.
Read it and type `y` only if you agree. No administrator rights, no `PATH` change. After an interruption run it again.

```bash
powershell.exe -ExecutionPolicy Bypass -File "$(wslpath -w ~/dincharya-m11/android-tools/setup.ps1)"
```

It ends with `DONE. The Android tools are ready.` Claude never answers the licence question and no script does.
Check: `~/venvs/m2-context-safe/bin/python -B android-tools/preflight.py`. Everything except `android/` must say OK.

Google calls `sdkmanager` [deprecated](https://developer.android.com/tools/sdkmanager) in favour of `android sdk install`, which is in the same package. It is used here because its licence question is documented.
The new command's page says nothing about licences, and it reports usage to Google unless `--no-metrics` is given.

## 5. Windows or WSL?

| | Windows | WSL |
| --- | --- | --- |
| Memory | Own processes. Windows had 0.9 to 1.1 GB free, and could still reserve 7 to 8 GB by swapping | Comes from the same 15.7 GB. 4 to 5 GB free inside WSL, but the personal bot and its database live there; a build that takes too much could end them |
| 2,000 small files | 1.5 s on the Windows disk (measured) | 0.07 s on the WSL disk. From WSL to `C:`: 25 s, so never build or edit across |
| Phone | `adb` sees USB and Wi-Fi directly | No USB without an extra driver (usbipd, administrator). Installing through the Windows `adb.exe` would still work |
| Starting and stopping | Needs care, section 7 | Simple |
| Later Android Studio | Same tools | A second set of tools |

WSL is better for files and for control. Windows wins because a build cannot harm the bot, the phone is reached without a driver, and it is the direction of the [roadmap](../ANDROID-FIRST-ROADMAP.md#development-environment-recommendation).
**When to change:** if the second build of an unchanged project takes more than five minutes or Windows becomes unusable, build in WSL with a 3 GB limit (`systemd-run --user --scope -p MemoryMax=3G`), and keep only `platform-tools` on Windows.

**Memory settings** for `android/gradle.properties`:

```properties
org.gradle.jvmargs=-Xmx1536m -XX:MaxMetaspaceSize=512m -Dfile.encoding=UTF-8
kotlin.compiler.execution.strategy=in-process
org.gradle.workers.max=2
org.gradle.parallel=false
org.gradle.caching=true
android.useAndroidX=true
```

Tests: `maxParallelForks = 1`, `maxHeapSize = "1g"`. One Java process builds and compiles Kotlin; a second exists only while tests run. Expected peak 2.5 to 3 GB (estimate). `build.py` uses `--no-daemon`, so the memory is free again afterwards.
Before a build, close the browser. `preflight.py` says how much is free.

## 6. Checkout and writers

- One Git checkout per agent, in WSL, as today. There is **no** second checkout on Windows.
- `build.py` takes a committed revision, writes it as one file to `C:`, and Windows unpacks it into `src`. Files that the revision no longer has are deleted; build results stay. It refuses changes in `android/` that are not committed.
- A lock lets only one script use `src`. `gradlew.bat` needs Windows line ends: A1 adds `*.bat text eol=crlf` to `.gitattributes`.
- A1 also adds `*.keystore`, `*.jks`, `local.properties`, `android/.gradle/` and `android/**/build/` to `.gitignore`. Today only `*.key` and `*.pem` are covered.

## 7. How Claude starts Windows programs from WSL

| Point | Rule | Measured |
| --- | --- | --- |
| Quoting | `powershell.exe -EncodedCommand` with the whole text in Base64. No quoting between the two systems and no execution policy | Quotes, `$` and Hindi letters arrive |
| Settings | `JAVA_HOME`, `ANDROID_HOME`, `GRADLE_USER_HOME`, `ANDROID_USER_HOME` are set only inside that call | yes |
| Exit code | WSL sees only the last 8 bits: 300 arrives as 44, and 256 would look like success. So the script answers only 0, 1 or 124 | yes |
| Time limit | The limit runs inside Windows; WSL waits one minute longer | A 60-second command was ended after 3 s and left nothing behind |
| Ending | If WSL ends `powershell.exe`, programs started by it **keep running**. So the script ends its own process tree, then every `java.exe` whose file is in our private `jdk` folder. No other Java can match | tree yes, Java not yet |
| Output | Into a file, never a pipe: the `adb` server would hold the pipe open | |
| Heavy work | `build.py` starts only under `~/dincharya-handoff/tools/idle-run.sh`, so never beside L2, L3, the full offline suite or the nightly maintenance | refusal yes |

`idle-run.sh` ends the job when the owner starts an upgrade. That signal reaches `build.py`; A1 must check once that no Java stays.

## 8. Keys, Studio, emulator

**Debug key.** The first build creates `user-home\debug.keystore` by itself. It is not a secret, but it is never committed. If it is lost, the next APK does not install over the old one: remove the debug app and install again; only its cache is lost.
The key of the later personal app `app.dincharya` is different: losing it means losing updates. It is made in the release milestone, by the owner, with a backup. No M11 script can build a release.

**Android Studio** (1.5 GB installer, much more memory) is optional and later. It would need its own Git clone on Windows, and then that clone is the only writer for `android/`.

**Emulator.** Only for what the phone cannot show: another screen size or another Android version.

| | |
| --- | --- |
| Image | `system-images;android-36;aosp_atd;x86_64` (745 MB, made for tests), and the emulator itself (457 MB) |
| Memory | Google recommends 16 GB in the computer. Plan 2 GB for the device and about 1 GB more |
| Needs | Windows Hypervisor Platform: a Windows feature, administrator rights and perhaps a restart. A restart stops the personal bot for some minutes: owner's decision |
| Rule | **Never beside L2, L3 or a Gradle build.** Start it through `idle-run.sh`; one emulator; end it afterwards |

## 9. Undo

1. On the phone: uninstall "Dincharya dev", **Revoke USB debugging authorisations**, switch Developer options off.
2. In PowerShell: `& "$env:LOCALAPPDATA\dincharya-android\sdk\platform-tools\adb.exe" kill-server`, then `Remove-Item "$env:LOCALAPPDATA\dincharya-android" -Recurse -Force`.
3. `adb` always keeps its key in `%USERPROFILE%\.android`. Delete `adbkey` and `adbkey.pub` there, if nothing else uses `adb`.

There is no installer entry, no service and no changed `PATH`.

## 10. The phone (owner, about 5 minutes)

Names differ a little between makers.

1. **Settings → About phone**. On Samsung also **Software information**. Tap **Build number** seven times and enter the phone PIN. "You are now a developer" appears.
2. Note the **Android version** on the same page and tell Claude: it decides `minSdk` and wireless debugging.
3. **Settings → System → Developer options**: switch on **USB debugging**.
4. Use a cable that also carries data. Unlock the phone. In WSL: `~/venvs/m2-context-safe/bin/python -B android-tools/preflight.py --phone`.
5. The phone asks **Allow USB debugging?** Tick "Always allow from this computer" only if you want that, then **Allow**. Run step 4 again: "phone connected and allowed".

If Windows does not see the phone, try another cable, then wireless. The [driver of the maker](https://developer.android.com/studio/run/oem-usb) comes last; it needs administrator rights.

**Wireless** (Android 11 or later, same Wi-Fi, only at home): Developer options → **Wireless debugging** → **Pair device with pairing code**. Then in PowerShell, with the address and port that the phone shows:
`& "$env:LOCALAPPDATA\dincharya-android\sdk\platform-tools\adb.exe" pair ADDRESS:PORT`. It asks for the six digits.

**What this permits.** While it is on, this computer can install and remove apps, see the screen, read logs of all apps and copy the shared storage of the unlocked phone. Therefore:

- The scripts touch only `app.dincharya.dev` and its test package, and refuse every other id. They read the log only by the process number of our app, and take a picture only while our app is in front.
- Never allow another computer. Switch USB debugging off when testing is over. Some banking apps refuse to run while it is on.
