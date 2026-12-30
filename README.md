<img src="docs/pulsedroid.svg" width="64" height="64" alt="" align="right">

# PulseDroid

Run a personal **PulseChain mainnet RPC** on an ARM64 Android phone with [Homedroid](https://github.com/sudiptacmd/homedroid). The node discovers peers automatically and verifies recent balances and contract reads. Running it requires no wallet, payment, root access or hosted RPC account.

[Installation guide](docs/INSTALLATION.md) · [0.3.3 beta release](https://github.com/Moskyera/PulseDroid/releases/tag/v0.3.3-beta) · [Mainnet tests](VERIFICATION.md) · [Technical notes](TECHNICAL.md)

## Start with Homedroid

> **Already installed from Git on main?** Connect to Wi-Fi and tap **Deployments → pulsedroid → Redeploy** once in Homedroid. This briefly stops the node and downloads about 83 MiB. Version 0.3.3 includes [two security fixes for peer connections](TECHNICAL.md#what-changed) and changes your execution peer ID once. Keep your data and settings. [Check the update](docs/INSTALLATION.md#update-an-existing-installation).

1. Install [Homedroid 2.1.1 for ARM64](https://github.com/sudiptacmd/homedroid/releases/tag/v2.1.1) if needed. Choose `homedroid-2.1.1-arm64-v8a.apk`. Tap **Start server**.
2. In the Homedroid app, tap **Deployments → New deployment → From Git**. Set **Name** to `pulsedroid` and **Port** to `8545`. Use the copy button below to paste this single line into **Repository URL**.

   ```text
   https://github.com/Moskyera/PulseDroid.git
   ```

3. Keep **main** and **Detect automatically** selected. Leave commands and environment variables blank. Keep automatic redeployment, replication and load balancing off. Tap **Create**.
4. On the same phone, tap **Open** in Homedroid or visit [the dashboard](http://127.0.0.2:8545/dashboard) in your browser. The startup page refreshes automatically. **Running** means Homedroid has started the process. Wait for **four green checks** on the dashboard before using the RPC.

**Seeing a password prompt at `localhost:8800`?** That is the Homedroid control panel. Tap **Deployments** directly in the Homedroid app to manage the installation. The PulseDroid dashboard below opens without a password.

**If Open shows “Connection refused” at `127.0.0.1:8545`**, open the address below in the browser on the phone running PulseDroid. For an older **From Git** installation on `main`, tap **Deployments → pulsedroid → Redeploy** once to update the shortcut. This briefly restarts the node.

```text
http://127.0.0.2:8545/dashboard
```

> **If Homedroid says `repo must be an https:// or git@ URL`**, clear the **Repository URL** field and copy the GitHub URL from step 2. It must start with lowercase `https://`. If the error persists, type that prefix by hand, then paste `github.com/Moskyera/PulseDroid.git` after it.

Homedroid runs PulseDroid inside its Linux environment. On first start, the installer downloads the ARM64 package from this repository's release, checks its SHA-256 digest and starts **Eco** with **transaction broadcast off**. Later starts verify and reuse the local copy. No separate PulseDroid APK, terminal command, GitHub token or manual upload is needed.

**For screen-off use**, open Homedroid **Settings → Phone & permissions → Background running → Allow**. Accept the Android prompt, verify **Allowed** and keep the server running. Battery use can increase. [Check your phone with the screen locked](docs/INSTALLATION.md#5-test-with-the-screen-locked).

## Will my phone work?

Homedroid 2.1.1 requires Android 8.0 or newer. This build requires a **64-bit ARM processor, 64-bit Android and 64-bit Alpine**. Use an updated phone with reliable, unmetered Wi-Fi.

| Suggested starting point | Eco · default | Home · dedicated phone |
| --- | --- | --- |
| Processor | Modern 4-core ARM64 | Recent 8-core ARM64 |
| Physical RAM | 6 GB or more | 8 GB or more |
| Free internal storage | 8 GB or more | 10 GB or more |

These are estimates for testing. Physical phone measurements are still pending. [See the memory, storage and peer settings](docs/INSTALLATION.md#1-check-your-phone).

## Use the local RPC

| On this phone | Value |
| --- | --- |
| Dashboard | [http://127.0.0.2:8545/dashboard](http://127.0.0.2:8545/dashboard) |
| Wallet RPC URL | `http://127.0.0.2:8545` |
| Network | PulseChain mainnet |
| Chain ID | `369` (`0x171`) |
| Currency | PLS |

Use a wallet that accepts a local HTTP RPC. Connect dapps through your wallet. **Never enter a seed phrase or private key in PulseDroid or Homedroid.** Keep the unauthenticated RPC on loopback. Other apps on the phone may reach it. [Desktop wallets can use a private SSH tunnel](docs/INSTALLATION.md#optional-desktop-connection).

The dashboard shows consensus sync, recent blocks, peers and a verified state read. If a proof is missing, PulseDroid continues searching. **A failed read does not mean a zero balance.** PulseDroid uses no external execution RPC. Initial consensus sync trusts a [PulseChain checkpoint](https://checkpoint.pulsechain.com) and peer discovery uses a signed DNS directory. This is a recent-state client with optimistic consensus.

## What has been tested?

The packaged **0.3.3 beta** passed **17 of 17 mainnet read checks** under ARM64 emulation, including WPLS, HEX, PLSX and the PulseX V2 router. The first verified WPLS sample took 3 minutes in this Eco run with an empty data directory. Startup time depends on available peers. [Test results and limits](VERIFICATION.md).

> **Experimental beta.** Test this release on your own phone with the screen locked. Continuous availability and compatibility with specific wallets or dapps remain unverified. Keep your previous RPC available. The read checks do not cover staking, swaps or sending transactions. On-chain transactions require a separate wallet and network fees.

- [Download the four-language guide](https://github.com/Moskyera/PulseDroid/releases/download/v0.3.3-beta/START.html) and open it locally in English, Ελληνικά, Français or Deutsch.
- [Use the optional manual ZIP installation](docs/INSTALLATION.md#optional-zip-fallback) if Git is unavailable.
- [Report a device test](https://github.com/Moskyera/PulseDroid/issues/new?template=device-report.md) with private information removed.

## Credits and source

PulseDroid is an independent mobile adaptation of [Dev Juyoung's PulseChain Lite RPC v0.9.12](https://gitlab.com/DevJuyoung/pulsechain-lite-rpc/-/tree/53fae7a302a043c1be6568d473bbd5489f98a83b). Homedroid is a separate project. See the [build instructions](TECHNICAL.md#build), [upstream documentation](UPSTREAM.md), [license](LICENSE.txt) and [third-party notices](mobile/NOTICE.txt).
