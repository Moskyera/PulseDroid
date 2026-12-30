# PulseDroid 0.3.3 beta technical notes

See the [installation guide](docs/INSTALLATION.md) for the three-field Homedroid setup. Download [START.html](https://github.com/Moskyera/PulseDroid/releases/download/v0.3.3-beta/START.html) for English, Ελληνικά, Français and Deutsch.

## From Git startup

Homedroid detects Python from the root `requirements.txt`. The [bootstrapper](main.py) uses the Python standard library. On the first run it downloads a specific release over HTTPS and checks the length and SHA-256 digest before extraction. It verifies the pinned manifest and every file in a temporary directory, then renames that directory into place. A restart checks the cached files under `~/.pulsedroid-runtime` without fetching the ZIP again. If a check fails it attempts to restore the package from the pinned release. The cache is separate from the node data under `~/.pulsedroid`.

The Git bootstrapper starts Python with `-E -s -B` and runs the verified [supervisor](mobile/main.py) on the main thread. Homedroid can signal the same process throughout startup. The supervisor also works directly from the manual ZIP. A release checksum depends on trusting the Git revision that specifies it. Keep automatic redeployment off and review branch changes before redeploying. A new build needs its own release URL, byte length, package digest and manifest digest in the root entry point.

The [Open shortcut](homedroid_open.py) is specific to the updated Git launcher. The [in-app panel](https://github.com/sudiptacmd/homedroid/blob/v2.1.1/app/src/main/assets/dashboard.html#L3270-L3273) opens deployments on `127.0.0.1`. A local listener there handles browser navigation to the root on port 8545. During installation it shows a waiting page. After verification, each visit checks the dashboard and redirects to the fixed `http://127.0.0.2:8545/dashboard` URL when available. It never forwards browser headers or RPC calls. If the shortcut port is occupied, the supervisor can still run on the original address. The direct link also works with the initial release and manual ZIP.

No wallet, subscription, recovery phrase, private key or payment is needed to run PulseDroid. P2P participation uses bandwidth, storage and battery. Transfers and interactions that change state require a separate wallet and incur network fees. Exchange fees may also apply.

**Experimental.** The ARM64 mainnet test reached verified WPLS balance, HEX and PulseX V2 reads after an initial wait for SNAP peers. See [measurements and limitations](VERIFICATION.md). This release has no demonstrated 24/7 uptime. Do not select this beta as your only wallet endpoint. Never interpret a pending or failed read as zero.

## What changed

### 0.3.3 · Peer connections

The original vendored files under `github.com/ethereum/go-ethereum` matched [Go-Pulse revision `60db0c8ad721b778c4ddfd0d72c0e675f1bb472a`](https://gitlab.com/pulsechaincom/go-pulse/-/tree/60db0c8ad721b778c4ddfd0d72c0e675f1bb472a) byte for byte before mobile changes. PulseDroid adds DNS discovery from that revision and a [local discovery helper](pulselite/vendor/github.com/ethereum/go-ethereum/p2p/discover/pulsedroid.go). See [NOTICE](mobile/NOTICE.txt) for the other mobile changes.

The `0.9.12-pd.5` execution client backports two complete files from Geth v1.16.9, [ecies.go](https://github.com/ethereum/go-ethereum/blob/v1.16.9/crypto/ecies/ecies.go) and [curve.go](https://github.com/ethereum/go-ethereum/blob/v1.16.9/crypto/secp256k1/curve.go). They include the ECIES input length check for [CVE-2026-22862](https://github.com/ethereum/go-ethereum/security/advisories/GHSA-mr7q-c9w9-wh4h) and public key validation for [CVE-2026-26315](https://github.com/ethereum/go-ethereum/security/advisories/GHSA-m6j8-rg6r-7mv8).

The curve file also includes the [CVE-2026-26314](https://github.com/ethereum/go-ethereum/security/advisories/GHSA-2gjw-fg97-vg3r) check. The shipped mobile build uses a different implementation with CGO disabled. The release script checks both file hashes before compilation.

Following [Geth's key rotation recommendation](https://github.com/ethereum/go-ethereum/releases/tag/v1.16.9), the mobile client creates `~/.pulsedroid/execution/p2p/nodekey-v2` once and reuses it across restarts. The old key and existing data stay on disk. Only the execution peer ID changes. If you have configured a static connection to this phone on another node, update that node's entry.

For [CVE-2026-22868](https://github.com/ethereum/go-ethereum/security/advisories/GHSA-mq3p-rrmp-79jg), the [mobile release build](mobile/build.py) rejects Geth's `eth/fetcher` package in the dependency list. The [peer handler](pulselite/internal/p2pnet/node.go) ignores incoming transaction announcements. These targeted checks cover specific advisories. PulseDroid has no independent security audit.

### 0.3.2 · Execution liveness and dashboard load

The supervisor checks the local metrics service, the engine JWT file and a loopback `eth_chainId` request for PulseChain 369. The three-second HTTP timeout is unchanged. The check never requests the full dashboard snapshot. These periodic POST requests contribute to the dashboard's RPC request count and average latency. After startup, HTTP 429 means the listener is busy if the other local checks pass. Initial startup still requires a valid chain ID. Five failed observations spaced at least 15 seconds apart trigger a restart of the affected child. The log identifies the failing check. Readiness still depends on the consensus head, execution peers and recent verified state.

The history scan remembers successful body decodes in a bounded cache of 2,048 digests. It reads the stored bytes again before using a cached result, so missing or damaged entries remain detectable. The mobile dashboard separately caches fee samples for up to 32 block hashes. The wallet fee estimator keeps its original path. Neither cache stores balances or bypasses account proofs.

### 0.3.1 · Android consensus listener

The default wildcard P2P listener can activate a network interface watcher on Android. A reported failure showed `rtnetlink socket closed` followed by Lighthouse exiting after initialization. Both [libp2p TCP](https://github.com/libp2p/rust-libp2p/blob/libp2p-tcp-v0.41.0/transports/tcp/src/lib.rs#L384-L399) and [QUIC](https://github.com/libp2p/rust-libp2p/blob/libp2p-quic-v0.10.2/transports/quic/src/transport.rs#L460-L471) use a different code path for an explicit listener address.

The supervisor asks the kernel to select the local IPv4 source address for an existing PulseChain bootnode via UDP connect and getsockname. It sends no datagram in this check. It uses this address for Lighthouse `--listen-address`, leaving HTTP APIs on loopback. If IPv4 is unavailable at startup it waits for a route. Two consecutive samples showing the same new address trigger a Lighthouse restart with the existing database. A single missing or changed sample leaves the running clients alone.

### 0.3.0 · Peer discovery and recovery

On restart, up to 16 public peers learned on this device supplement the default bootnodes. The client must verify new proofs. With one recent provider, the node can request neighbors once a minute and independently check a standby peer every 30 seconds using the public WPLS account. It skips these extra checks while two recent providers are connected. No peer addresses from our mainnet test are bundled.

When proofs stop arriving, the node asks one known PulseChain peer for neighbors every 12 seconds. It checks up to six new records per round and skips previously requested identities for ten minutes. A newer sequence in a discovery pong also triggers a signed record check. These records are candidates only. An unproven silent peer normally waits five minutes before another trial. Previously verified providers and remembered SNAP candidates can retry after one minute during an outage.

The dashboard displays balance replies and attempts since execution started. The local `/api/status` field `peerDiagnostics` reports protocol attempts, replies, timeouts, empty and rejected replies, valid proofs, discovery counts and current eth/69 SNAP connections. The optional JSONL monitor includes numerical `peer_counters` from the status response. Cancelled or pending attempts can leave a gap between totals. A reply can be empty or invalid. Only verified proofs count toward state readiness.

This independent fork is based on [Dev Juyoung's PulseChain Lite RPC v0.9.12](https://gitlab.com/DevJuyoung/pulsechain-lite-rpc/-/tree/53fae7a302a043c1be6568d473bbd5489f98a83b). See [NOTICE](mobile/NOTICE.txt) and [the original README](UPSTREAM.md). The desktop Docker deployment referenced there is outside the mobile source bundle.

* The Go executable is compiled for Linux ARM64, with CGO disabled. It enforces loopback RPC, Engine, metrics and beacon client settings. Public RPC forwarding, hybrid and validator modes are disabled in this build. A regular desktop Go build without the mobile linker flag retains the upstream defaults. Use the packaging tool.
* Startup uses the ten PulseChain bootnodes and the signed DNS tree chosen by [Go-Pulse](https://gitlab.com/pulsechaincom/go-pulse/-/blob/master/params/bootnodes.go). The DNS resolver sees peer-directory lookups. Go-Pulse verifies the directory and node records. Unverifiable entries are dropped. The mobile build checks single-account proofs before remembering a responding peer. A bounded worker retries saved addresses and refreshes discovery during outages. Peer discovery can fail on a restricted network. The wallet endpoint never falls back to a hosted RPC.
* The supervisor starts execution before Lighthouse and monitors both local APIs. A crash restarts that process independently, with retry delays from 2 to 180 seconds. A slow startup has a grace period. Five consecutive local liveness failures trigger recovery. Waiting for peers or state proofs does not trigger a restart. A recent sync marker allows the last six hours of consensus progress to be reused after a short stop. Cold starts and disk rotations refresh **only the dedicated Lighthouse database**. A refresh may interrupt reads. The execution client stops at its hard disk limit. A full Homedroid shutdown also stops the supervisor.
* The mobile client tries up to three new eth/68 + snap peers in Eco and four in Home independently of the history-only quota. A peer can leave the trial pool by returning a valid proof. The client also accepts eth/69 + snap peers. Negotiating snap does not prove that the peer can serve the current state. When no proof is available, readiness stays off and the search continues. The vendored discovery package includes a small table readiness query so the initial UDP pings wait until discv4 can process reciprocal contacts. Direct TCP discovery starts immediately.
* Trust in the checkpoint and in optimistic consensus is required. This is a recent-state client. It cannot provide an archive or validate every block.
* The dashboard uses real status and readiness data, automatically detects the browser language and saves a manual override locally. The Go memory display covers the execution runtime only. Technical logs and JSON-RPC errors use English.
* The phone serves recent reads at http://127.0.0.2:8545 and supports the same workflow through an authenticated SSH tunnel on another device. Only give an SSH key to an owner of the server. It grants shell access. Neither profile opens the RPC to the LAN. The peer transports still use the network. The RPC port is shared with other apps on the phone and is unauthenticated. Websites with unrelated origins are refused. Do not configure a public tunnel or reverse proxy.
* Start with PD_BROADCAST=0. The optional switch permits relaying already signed, chain-protected transactions only after readiness checks. It is experimental. There are no wallet keys in the distribution. Do not enter a recovery phrase, use a funded wallet for initial testing, or put secrets in deployment settings. The Engine API JWT and network identity are created privately at runtime.

## With the screen locked

Homedroid 2.1.1 uses a foreground service and holds CPU and Wi-Fi locks while the server is running. In Homedroid, open **Settings → Phone & permissions → Background running → Allow**. Accept the system prompt and confirm **Allowed**. Keep the server running. **Settings → Server → Start on boot** concerns device restarts. These settings affect the entire Homedroid server in both Eco and Home. Exemption from battery optimization can increase power use. Python cannot grant or check the Android exemption. Some devices still restrict background Wi-Fi, especially under Low Power Standby.

The supervisor checks Linux suspend-aware elapsed time where available. After a sleep of three seconds or a 30-second gap between supervisor iterations, it drops the previous missed health checks and checks both local services again. It keeps existing peers and does not restart healthy processes just because the screen went off. It cannot run during suspension. This logic complements the host's Android controls.

For a one-hour test, wait for a verified read. Leave the phone unplugged and stationary on Wi-Fi. On a second computer, keep the SSH tunnel open and run this from the extracted source directory. Lock the phone after the first success. Keep the computer awake.

```sh
python3 mobile/soak.py --ssh --screen-off --count 61 --interval 60 --jsonl lock.jsonl
```

The option does not control the screen or detect its lock state. It fails on an unsuccessful sample, a skipped slot, a detected server uptime reset, a sample longer than its interval, or a gap exceeding the interval by over three seconds. On Linux the sampling device can also report its own suspend time via CLOCK_BOOTTIME. When sampling over SSH, the computer's clock measures the intervals and phone or tunnel failures appear as failed reads. Active SSH traffic may affect power behaviour. Repeat under ordinary use with local monitoring. A pass cannot rule out interruptions between probes.

See the [Homedroid service](https://github.com/sudiptacmd/homedroid/blob/v2.1.1/app/src/main/java/dev/homedroid/ServerService.kt#L217-L237), [background permission check](https://github.com/sudiptacmd/homedroid/blob/v2.1.1/app/src/main/java/dev/homedroid/SettingsActivity.kt#L304-L306), [Android Doze](https://developer.android.com/training/monitoring-device-state/doze-standby) and [Low Power Standby](https://developer.android.com/reference/android/os/PowerManager#isLowPowerStandbyEnabled%28%29).

## Balance verification and recovery

* The default is automatic. Direct TCP candidates need the active fork. Older signed directory entries can still assist UDP discovery. The local list of candidate SNAP records is bounded and separate from peers that have actually returned proofs. The client can retry advertised endpoints after a busy connection or a restart.
* The primary query is SNAP GetAccountRange. If it fails, the mobile client requests a bounded set of account trie nodes via SNAP GetTrieNodes. Both routes require a verified account path tied to the same consensus-supplied root. An absent account also requires a valid proof. Empty replies, timeouts, excess data or incomplete paths fail. A balance request no longer depends on downloading contract bytecode. Requests that need bytecode still verify it.
* The status field `p2p.snap` counts negotiated sessions. `proofPeers` counts connected providers of valid account proofs in the last two minutes. The readiness check requires a recent successful WPLS state read on a canonical block and an active proof provider. The client checks block hashes so it can recheck a replacement block at the same height. A previously valid proof cannot answer for a new state root.
* Leave `PD_STATE_PEERS` unset for normal automatic peer discovery. Operators who already have a compatible full node can optionally supply one or two comma-separated public enode identities with numeric IP and TCP port. LAN addresses work for an operator's own nodes. This enables direct devp2p connections only. Handshake, proof checks and automatic peer discovery remain enabled. Do not enter an HTTP URL, password or key.

## Wallet and application checks

Use the local endpoint or the SSH tunnel described in the guide. The wallet must support a custom loopback HTTP endpoint. Connect HEX or PulseX to the wallet through its provider. Website requests to this RPC from unrelated origins are refused. A website may use its own data service for some content.

Native clients that send no Origin header need no origin configuration. For an extension that sends Origin, optionally set `PD_WALLET_ORIGINS` to its exact verified `chrome-extension://` origin with the 32-character ID or `moz-extension://` origin with its UUID. You may allow up to four comma-separated extension origins. Never add website URLs. Cross-origin access is restricted to POST and preflight on the RPC root. Origin filtering does not authenticate other apps on the same device.

Run the following on the computer with the SSH tunnel open. Inside the deployed folder run `python3 wallet_check.py` instead.

```sh
python3 mobile/wallet_check.py --ssh
```

For a single configured extension, append `--origin` followed by that exact extension origin to exercise the preflight and response headers. This diagnostic uses local reads only. It checks network identity, block number, gas fees and readiness. Once ready, it checks balance, nonce, deployed bytecode, WPLS/HEX/PLSX decimals, HEX currentDay, PulseX V2 router factory and an estimate for a read-only call at one block height. Check for skipped or failed tests. These checks do not exercise a live wallet UI, signature, swap or broadcast.

The test contract addresses are from [HEX](https://hex.com/), [PulseX](https://pulsex.com/) and the [PulseX interface release](https://gitlab.com/pulsechaincom/pulsex-server/-/tree/e5733524b69ef3e394132e00b49663a784ee8f97/pkg/app/dist/static/js). They are test targets only.

## Build

The release build uses Linux and Go 1.26.12. Use Python 3.11+ and the same Go version for a repeat build. No Android SDK, compiler toolchain for C, Docker daemon, pip packages or Go module downloads are needed. From the extracted source directory run

```sh
python3 mobile/build.py --cache ./runtime-cache
```

The script downloads pinned artifacts from GitLab and Debian, checks their SHA-256 values, assembles the private glibc runtime, builds the Go binary from vendored sources and writes the installation ZIP. GitLab did not provide a separate release signature for the portable Lighthouse executable. Its hash was recorded from the downloaded release. The package checksums detect accidental changes. They are not publisher signatures. Keep the verified artifacts for repeat builds, since external release links may expire.

```sh
python3 mobile/build.py --cache ./runtime-cache --offline --out PulseDroid-ARM64.zip
```

The deployment uses Homedroid's Python runtime and its default main.py entry point. Alpine still needs the CA bundle and Python. The glibc loader is invoked with a private library path for Lighthouse only. No system libraries are replaced. Data lives in the shared Alpine home under /root/.pulsedroid, outside /srv. Install only trusted modules. Homedroid's PRoot shares the Android app account. See [Homedroid's documentation](https://github.com/sudiptacmd/homedroid).

## Testing on Linux

```sh
python3 -B -m unittest discover -s tests
(cd mobile && python3 -B -m unittest test_launcher test_wallet_check test_soak test_build_security)
node mobile/test-dashboard.cjs
(cd pulselite && CGO_ENABLED=0 GOPROXY=off GOFLAGS=-mod=vendor go test -count=1 -timeout 180s ./...)
```

Run as an ordinary Linux user. Several upstream tests depend on Unix file permissions, signals and symlinks. The Go 1.27 JSON decoder changed a string which one upstream error test compares exactly. Go 1.26 is the tested build family.

On the phone, use the four checks on /dashboard. HTTP 200 from /ready means the consensus, recent head, execution peers and state probe are all ready. HTTP 503 means the endpoint is still unsuitable for use with a wallet. A valid eth_chainId alone proves only that the server is running. For a live check, run the following in the deployment directory or from this source tree on the computer with the SSH tunnel active.

```sh
# Phone, From Git deployment
python3 mobile/probe.py
# Phone, manual ZIP deployment
python3 probe.py
# Computer, from this source directory
python3 mobile/probe.py --ssh
```

The probe checks the WPLS balance and decimals at the same recent block. It uses no wallet. For repeated checks, run the following from the source bundle on the computer with the SSH tunnel open.

```sh
python3 -u mobile/soak.py --ssh --count 1440 --interval 60 --jsonl phone-test.jsonl
```

Each sample repeats the verified read. The summary distinguishes startup failures from interruptions after the first success and reports latency, skipped sample slots and consecutive failures. The optional JSONL file appends a separate run ID per invocation. A dropped tunnel also fails a sample. The counts measure sampled availability, cannot detect short interruptions between samples, and do not establish continuous uptime. The script exits with status 1 if any sample failed. Sampling uses data and power. Test both profiles with the screen locked, after a Wi-Fi interruption, and after reopening Homedroid.

Before relying on this beta for daily use, measure temperature, memory consumption, network usage, restarts and screen-off behaviour on real ARM64 phones. Check both profiles and the specific wallet's support for loopback HTTP. This beta has no independent security audit or Android hardware certification.
