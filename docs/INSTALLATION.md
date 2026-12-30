# Install PulseDroid on an Android phone

Run a personal PulseChain mainnet RPC in Homedroid. The default profile is **Eco** with **transaction broadcast off**. You can install and verify it without a wallet, root access or a paid RPC provider.

> **Beta.** [Mainnet read tests](../VERIFICATION.md) ran under Linux ARM64 emulation with QEMU. This version still needs a locked-screen test in Homedroid on a physical Android phone and testing with a wallet app. Keep your previous RPC available. Never enter a seed phrase or wallet private key. This release has no independent security audit.

## Quick start with Homedroid From Git

1. On a [64-bit ARM phone](#1-check-your-phone), [install Homedroid](#2-install-homedroid) if needed. Tap **Start server**.
2. Select **Deployments → New deployment → From Git**. Set **Name** to `pulsedroid` and **Port** to `8545`. Copy the following line into **Repository URL**.

   ```text
   https://github.com/Moskyera/PulseDroid.git
   ```

3. Keep branch **main** and runtime **Auto** (shown as **Detect automatically**). Leave build command, start command and environment variables blank. Keep **Redeploy when the branch changes**, **Replicated** and **Load-balance across phones** off. Tap **Create**.
4. Tap **Open** in the control panel on the phone or visit [http://127.0.0.2:8545/dashboard](http://127.0.0.2:8545/dashboard). Wait for **Ready** and [four green checks](#3-verify-the-node). The wallet RPC is `http://127.0.0.2:8545` without `/dashboard`.

On first launch the installer fetches the pinned ARM64 ZIP from GitHub Releases and checks its SHA-256 digest before extraction. It reuses the runtime under `~/.pulsedroid-runtime` on later starts. Homedroid [detects Python](https://github.com/sudiptacmd/homedroid/blob/v2.1.1/app/src/main/java/dev/homedroid/DeployCore.kt#L23-L36) and [starts the root `main.py`](https://github.com/sudiptacmd/homedroid/blob/v2.1.1/app/src/main/java/dev/homedroid/DeployCore.kt#L65-L72). No manual ZIP upload is needed for this route.

[Optional ZIP fallback](#optional-zip-fallback) · [Connect a wallet](#4-connect-locally-or-through-ssh) · [Test the locked screen](#5-test-with-the-screen-locked) · [Troubleshooting](#troubleshooting-and-rollback)

## Update an existing installation

1. Connect to Wi-Fi. For a Git installation on `main`, tap **Deployments → pulsedroid → Redeploy** once. If pinned to a release, select `v0.3.3-beta` first. For a ZIP installation, upload the [new ARM64 package](#optional-zip-fallback) to the existing deployment. Keep your data and settings.
2. After restart, check the dashboard or [local status](http://127.0.0.2:8545/api/status) for `0.9.12-pd.5`. Git installations also log `[PulseDroid v0.3.3-beta] Verified ARM64 package`. Wait for four green checks.

This update includes [two security fixes for peer connections](../TECHNICAL.md#what-changed). On first launch the execution client creates a new peer ID and keeps it for later starts. The old key and existing data stay on disk. Wallet addresses are unaffected. If another node has a static entry for this phone, update that entry.

## 1. Check your phone

Homedroid 2.1.1 requires Android 8.0 or newer (API 26). PulseDroid also requires **64-bit ARM Android** and a **64-bit ARM Linux environment** inside Homedroid. A 64-bit processor running a 32-bit OS cannot run this build. Choose the `arm64-v8a` APK. The [Homedroid download guide](https://github.com/sudiptacmd/homedroid/blob/v2.1.1/README.md#download) lists the APKs and [Android documents the ARM64 ABI](https://developer.android.com/ndk/guides/abis#arm64-v8a).

If you already use Android Debug Bridge, run `adb shell getprop ro.product.cpu.abilist` from your computer. Look for `arm64-v8a`. You can skip this check if you install the ARM64-specific APK successfully.

### Suggested hardware

These are conservative starting estimates for a first trial. No minimum RAM, core count or Wi-Fi speed has been measured on a phone.

| Resource | Eco, recommended first | Home, for a dedicated phone |
|---|---|---|
| Physical RAM | 6 GB or more | 8 GB or more |
| Free internal storage before setup | 8 GB or more | 10 GB or more |
| CPU | Modern 4-core or better ARM64 | Recent 8-core ARM64 |
| Connection | Stable, unmetered Wi-Fi | Stable, unmetered Wi-Fi with room for more peers |

Use an Android version that still receives security updates. Prefer Wi-Fi 5 or newer with a strong signal. Enable automatic date and time. The phone needs DNS, HTTPS and outbound TCP and UDP connectivity. Guest networks and some VPNs block peer discovery. Keep the phone ventilated and check temperature, battery drain and data use during the first run.

### Configured limits and targets

| Setting | `eco` | `home` |
|---|---:|---:|
| Execution cache | 256 MiB | 512 MiB |
| Execution Go memory target | 512 MiB | 896 MiB |
| Worker setting per runtime | 2 | 4 |
| Execution peer limit + consensus peer target | 16 + 16 | 32 + 32 |
| Execution data limit | 2 GiB | 3 GiB |
| Combined node data limit | 4 GiB | 6 GiB |

The Go memory target covers only the execution runtime. Lighthouse, Python, Homedroid and Android need additional memory. The [launcher](../mobile/main.py) refuses to start below **1 GiB free** and stops below **512 MiB free** during operation. The [node limits](../pulselite/cmd/pulselite/phone.go) leave other files, downloads and Android storage outside their budget. A checkpoint refresh can interrupt reads while Lighthouse rebuilds its local database.

## 2. Install Homedroid

Download `homedroid-2.1.1-arm64-v8a.apk` and `SHA256SUMS` from the [official Homedroid release](https://github.com/sudiptacmd/homedroid/releases/tag/v2.1.1). Compare the APK's SHA-256 digest with the entry for that filename. Stop if it differs.

| Computer | Command in the downloads folder |
|---|---|
| Linux | `sha256sum homedroid-2.1.1-arm64-v8a.apk` |
| macOS | `shasum -a 256 homedroid-2.1.1-arm64-v8a.apk` |
| Windows PowerShell | `Get-FileHash -Algorithm SHA256 -Path homedroid-2.1.1-arm64-v8a.apk` |

1. Install the verified APK on the phone, open Homedroid and tap **Start server**.
2. Open **Settings → Phone & permissions → Background running → Allow**. Accept the Android prompt, return to Homedroid and confirm **Allowed**. On Samsung, add Homedroid to **Never sleeping apps**. These settings apply to both profiles and can increase battery use.
3. If you want the server to return after a reboot, enable **Settings → Server → Start on boot**. Unlock the phone once after restarting and verify readiness again.
4. On the Homedroid home screen, tap **Deployments** to open the built-in panel. If you prefer to use a browser, `localhost:8800` is the Homedroid administration panel. Its login password is available on the Homedroid home screen under **Password → Copy password**. Use it only for Homedroid administration. The PulseDroid dashboard on port `8545` never asks for it.

Homedroid checks the [battery exemption](https://github.com/sudiptacmd/homedroid/blob/v2.1.1/app/src/main/java/dev/homedroid/SettingsActivity.kt#L304-L306) in its Android app. The Python deployment cannot grant that permission. See the [Homedroid setup instructions](https://github.com/sudiptacmd/homedroid/blob/v2.1.1/README.md#getting-started).

Continue with the [three-field Git setup](#quick-start-with-homedroid-from-git).

## 3. Verify the node

Open the deployment logs. The log should show `PulseChain 369`, your profile and `broadcast OFF`, followed by Lighthouse startup. A fresh start trusts `https://checkpoint.pulsechain.com` for the consensus checkpoint. Lighthouse follows consensus optimistically. PulseDroid verifies state proofs against the corresponding state root and keeps limited history. PulseDroid uses no external execution RPC.

On the **phone itself**, open [http://127.0.0.2:8545/dashboard](http://127.0.0.2:8545/dashboard). Use this exact loopback address even if Homedroid offers a LAN link.

1. Wait for four green checks covering consensus, a recent block, peers and a verified state read. First sync can take several minutes or longer.
2. Open [the readiness endpoint](http://127.0.0.2:8545/ready). Expect HTTP 200. HTTP 503 means the node is still unavailable. A peer can negotiate SNAP and never send a usable proof. In [local status](http://127.0.0.2:8545/api/status), `proofPeers` counts connected peers that provided a valid account proof in the past two minutes.

### Optional shell checks

In Homedroid's terminal enter `alpine` if you are in the SSH shell. Inside Alpine, use the commands for the method you chose.

**From Git**

```sh
cd /srv/pulsedroid
python3 mobile/probe.py
python3 mobile/wallet_check.py
```

**ZIP fallback**

```sh
cd /srv/pulsedroid
python3 probe.py
python3 wallet_check.py
```

Look for `PASS` on chain 369 and successful balance, WPLS, HEX, PLSX and PulseX V2 checks. The scripts use public contract addresses. They require no wallet address and never submit a transaction. If a check fails or gets skipped, wait and retry. **A failed balance read does not mean a zero balance.**

### Optional settings and updates

Both methods default to `PD_PROFILE=eco` and `PD_BROADCAST=0`. To switch to Home, open **Deployments → pulsedroid → Settings** and add `PD_PROFILE=home` under **Environment variables**. Keep broadcast off during testing.

For changes to take effect, select **Save settings**, then **Redeploy**. On a Git installation, **Redeploy** also fetches the current branch. Review changes first and keep automatic redeployment off. An ordinary server restart reuses the deployed version. Verify the profile, broadcast setting and readiness after each change.

## 4. Connect locally or through SSH

Choose a wallet that accepts local HTTP endpoints and custom PulseChain RPC settings. Use chain ID **369** (`0x171`) and symbol **PLS**.

| Wallet location | RPC URL |
|---|---|
| Same Android phone | `http://127.0.0.2:8545` |
| Computer with the SSH tunnel below running | `http://127.0.0.1:8545` |

Use the base URL without `/dashboard`. Keep the unauthenticated RPC on loopback. Other apps on the same device may reach it. Leave router forwarding, public tunnels, reverse proxies and Homedroid port-forwarding rules off.

### Optional desktop connection

1. Enable **SSH & SFTP** in Homedroid. In **Settings → SSH public keys**, add only your own computer's public key (typically the contents of `~/.ssh/id_ed25519.pub`). An authorized key grants administrative shell access to Homedroid. Keep the private key on the computer.
2. On the same trusted network, replace `PHONE_IP` with the phone's local IP address. If you changed Homedroid's SSH port, replace `8022` too. Verify the phone's [SSH host fingerprint](https://man.openbsd.org/ssh#VERIFYING_HOST_KEYS) before accepting the first connection.

```sh
ssh -N -o ExitOnForwardFailure=yes -p 8022 -L 127.0.0.1:8545:127.0.0.2:8545 PHONE_IP
```

3. Leave this terminal open. On the computer, open [the forwarded dashboard](http://127.0.0.1:8545/dashboard).
4. For desktop checks, download and extract **Source code (zip)** from the [same release](https://github.com/Moskyera/PulseDroid/releases/tag/v0.3.3-beta) on the computer. Open a second terminal in the extracted folder containing `mobile/`. With Python 3 installed, run `python3 mobile/wallet_check.py --ssh`.

If an extension needs cross-origin access, set `PD_WALLET_ORIGINS` to the installed wallet extension's exact verified origin and apply the [settings change](#optional-settings-and-updates). Supported origins start with `chrome-extension://` or `moz-extension://`. Omit paths and trailing slashes. Never add a website or wildcard. Repeat the desktop check with `--origin` followed by that exact origin. A dapp should connect through the wallet.

**Keep `PD_BROADCAST=0` for read-only use.** The experimental setting `PD_BROADCAST=1` permits relay of already signed, replay-protected chain 369 transactions once ready. It requires a restart. Signing belongs in the wallet. Transactions cost PLS for gas and an application may charge additional fees. The read checks do not test signing, swaps or transaction delivery.

## 5. Test with the screen locked

Homedroid's [foreground service](https://github.com/sudiptacmd/homedroid/blob/v2.1.1/app/src/main/java/dev/homedroid/ServerService.kt#L217-L237) holds CPU and Wi-Fi locks. [Android Doze](https://developer.android.com/training/monitoring-device-state/doze-standby), [Low Power Standby](https://developer.android.com/reference/android/os/PowerManager#isLowPowerStandbyEnabled%28%29) and manufacturer policies can still interrupt network access. Check your actual phone.

1. Wait for readiness. Leave the SSH tunnel open and keep the computer awake. From the same source checkout on the computer, start a one-hour test.

```sh
python3 mobile/soak.py --ssh --screen-off --count 61 --interval 60 --jsonl lock.jsonl
```

2. After the first `PASS`, lock the phone. For a battery test, disconnect its charger and leave the phone stationary within Wi-Fi range. Let all 61 samples finish.
3. Look for **61 successful reads, zero gaps, zero skipped slots and zero detected restarts**. The log records each sample. SSH traffic can affect sleep behaviour, and a successful sample can miss interruptions between checks.

## Optional ZIP fallback

Use this route if Git is unavailable or you prefer to verify and upload a fixed release manually. Choose one installation method. The Git and ZIP deployments would compete for the same name, ports and data directory.

1. Download **`PulseDroid-ARM64.zip`** and `SHA256SUMS.txt` from the [v0.3.3-beta release assets](https://github.com/Moskyera/PulseDroid/releases/tag/v0.3.3-beta). GitHub's automatic source archives lack the executable files.
2. Use the [checksum command for your computer](#2-install-homedroid), replacing the APK filename with `PulseDroid-ARM64.zip`. Match its digest against `SHA256SUMS.txt`. Stop if it differs.
3. In Homedroid choose **Deployments → New deployment → Upload an archive**. Enter `pulsedroid` and port `8545`. Keep **Detect automatically** or select **Python**. Leave build command, start command and environment variables blank. Leave replication and load balancing off.
4. Select **Create → Upload the project** and choose the intact ZIP. Follow the [same readiness checks](#3-verify-the-node). For an explicit start command, use `exec python3 main.py`.

See Homedroid's [archive upload guide](https://github.com/sudiptacmd/homedroid/blob/v2.1.1/docs/guides/deploy-hooks.md#github-actions-build-in-ci-upload-the-result).

## Troubleshooting and rollback

### Uptime drops while Homedroid shows Running

1. [Update the existing deployment](#update-an-existing-installation) if needed. Allow time for the 83 MiB download and resync.
2. Confirm that the dashboard shows `0.9.12-pd.5` and four green checks.
3. Record the block number and **Node resources → Uptime**, lock the phone for at least 15 minutes, then compare them again. A browser reconnect alone is inconclusive. A smaller uptime indicates the execution process restarted. A longer [independent test](#5-test-with-the-screen-locked) can detect interruptions between manual checks.

The older supervisor could stop a working RPC after five dashboard timeouts. Since version 0.3.2 the supervisor uses a small local chain ID request instead. The **Ready** check still requires a recent verified state read. A loss of peers alone does not trigger a restart.

If it happens again, look for `[PulseDroid] pulselite health check` immediately before the restart. The line gives the check number and reason. A line with `exited` indicates an exit the supervisor observed. The Homedroid log window holds only recent output. If needed, use **Settings → Access → Terminal & access history → Phone shell → Connect** and run this read-only filter. It prints only recognized supervisor messages, if present in the saved logs.

```sh
f="$HOME/../logs/deploy-pulsedroid.log"
cat "$f.1" "$f" 2>/dev/null | grep -Eo 'pulselite (health check [1-5] of 5 failed [|] (RPC timeout|RPC HTTP [0-9]+|RPC connection refused|RPC transport or response error|metrics health unavailable|engine JWT unavailable|unexpected chain ID response)|local API unresponsive|exited [(]-?[0-9]+[)])' | tail -12
```

This assumes the deployment name is `pulsedroid` and file logging is enabled. Empty output is inconclusive. Avoid sharing raw diagnostics. If you have to roll back a Git deployment, select your previous release tag and redeploy. Older releases lack the peer connection fixes and may have the original restart issue.

### Green Peers and red Consensus

The Peers check covers the execution client. The separate Lighthouse consensus client can still be offline. In **Deployments → pulsedroid → Logs**, look for `rtnetlink socket closed` followed by `All listeners are closed. Unable to listen`. On affected Android phones the old wildcard listener could fail immediately after the beacon database opened.

1. Connect the phone to Wi-Fi with IPv4 access. For **From Git** on `main`, choose **Redeploy** once. If you pinned a release, update the branch to `v0.3.3-beta` and redeploy. For manual installations, upload the new ARM64 ZIP. Leave the existing data directory in place.
2. Check for `[PulseDroid v0.3.3-beta] Verified ARM64 package` on Git deployments and `P2P bound to the active IPv4 route` in the startup log. If the launcher says it is waiting for IPv4, it will retry automatically. An older installation may refresh its consensus checkpoint during startup.
3. Check that Consensus stays reachable and the slot gap falls. The [local sync endpoint](http://127.0.0.2:3500/eth/v1/node/syncing) should return JSON on the phone once Lighthouse has opened its HTTP API. The node still needs all four green checks to serve verified reads.

Keep HTTP and wallet addresses unchanged. A change of Wi-Fi address can briefly interrupt sync while Lighthouse reconnects. Remove IP addresses, peer IDs and ENR records from logs before posting them.

### Running but Open shows “Connection refused”

Homedroid shows **Running** as soon as the process starts. The first download, package checks and node startup can still be in progress. The in-app **Open** button uses `127.0.0.1:8545`. The updated Git launcher displays a startup page there and redirects the browser once the dashboard responds. Wallets should still use `127.0.0.2:8545`.

1. In a separate browser on the phone running PulseDroid, open `http://127.0.0.2:8545/dashboard`. Use HTTP and the IP ending in **2**. A LAN address or another device will not reach this local service.
2. If the dashboard loads, let it sync. To update the shortcut on an older Git installation tracking `main`, choose **Deployments → pulsedroid → Redeploy** once. This pulls the current code and restarts the process. The manual ZIP and original `v0.3.0-beta` tag use the direct dashboard link.
3. If both addresses fail, open **Deployments → pulsedroid → Logs**. Wait for the package checks to finish. Look for `Verified ARM64 package`, `PulseChain 369` and `Starting Lighthouse`. If an error repeats, share only the relevant lines with tokens, addresses and keys removed.

### Other issues

| Symptom | Next step |
|---|---|
| Git setup fails | Check the exact repository URL, branch `main`, GitHub access and the deployment logs. Use the ZIP fallback if you cannot clone the repository. |
| Dashboard never opens | Check deployment logs, the ARM64 APK and the exact loopback address. Free conflicting local ports `8545`, `8551`, `6060` and `3500`. |
| Missing CA certificates | In Homedroid's Alpine shell run `apk add ca-certificates`, then restart the deployment. |
| Checksum mismatch | Stop and check the release and its published digest. Never bypass verification. For a manual upload, download a fresh ZIP and verify it again. |
| Recent block, pending state or HTTP 503 | Check automatic time, free space and Wi-Fi. Let peer discovery continue. Repeated restarts can prolong the wait. |
| Stops when locked | Recheck **Background running → Allowed**. If Android closed Homedroid, reopen it and start the server. Try Eco with fewer other apps running. |
| Desktop RPC stops responding | Check readiness on the phone first. If it passes, check the phone's current IP and reopen the SSH tunnel. |

To disconnect, restore your previous wallet RPC and press **Ctrl+C** in the SSH terminal. Remove unused SSH keys. On a dedicated phone, **Stop server** in Homedroid stops all hosted services. This leaves node data under `/root/.pulsedroid` in Alpine. Keep that directory private.
