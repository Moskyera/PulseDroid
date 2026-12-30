# PulseDroid verification

## 0.3.3 beta · Security update

The test ran the release ZIP on Linux using QEMU to execute the ARM64 binaries. An empty Eco data directory forced fresh discovery. The launcher verified the local ZIP and then checked the installed copy. Execution used PulseChain mainnet 369 in P2P mode with transaction broadcast disabled. The consensus client used its trusted initial checkpoint. Peer discovery used the normal bootnodes and signed DNS directory.

The first successful WPLS balance and decimals check was sampled 180 seconds after startup at block 28,439,236. All 17 read checks passed at that block, including HEX, PLSX and the PulseX V2 router. The earlier 11 samples were waiting for readiness. This timing is one observation and depends on which peers respond.

Over the first five minutes starting with that successful read, all 21 samples passed at 15-second intervals, from block 28,439,236 to 28,439,265. Each sample checked chain identity and queried the WPLS balance and decimals at the same block height on the local RPC. No restart was observed. See [MAINNET.html](https://github.com/Moskyera/PulseDroid/releases/download/v0.3.3-beta/MAINNET.html) for the extended run and sample counts.

### Release checks

- Both [security source files](TECHNICAL.md#what-changed) matched the corresponding Geth v1.16.9 Git blobs. The mobile dependency graph contained ECIES and excluded Geth's transaction fetcher. A regression test checked that transaction announcements do not trigger a fetch.
- A separate test started the shipped execution binary with explicit upstream and hybrid options against a loopback test listener. Both attempts exited with the P2P-only configuration error before making a connection.
- All 19 Go packages passed their tests on Linux amd64. The bootstrapper and mobile suites passed 65 Python tests. The dashboard checks covered English, Greek, French and German. The execution identity test verified that upgrades create a fresh P2P identity, preserve the old file and reuse the new identity on subsequent starts.

These are functional checks of the release, with no transaction signing or broadcast. They do not establish continuous availability, full execution validation or security against every peer. Android power management requires a separate physical device test.

## 0.3.2 beta · Supervisor recovery

The previous supervisor used a full dashboard snapshot to decide whether to restart execution. The message `pulselite local API unresponsive for five consecutive checks` identifies a supervisor action. In 0.3.1 the message could follow a failed metrics check, a missing engine JWT file or a failed dashboard request. It cannot identify which one failed.

We ran the packaged 0.3.1 and 0.3.2 supervisors against the same simulated clock, child processes and local HTTP services. Each scenario covered ten simulated minutes. Timeout exceptions were injected so this compares restart decisions, not wall-clock timing.

| Simulated condition | 0.3.1 execution restarts | 0.3.2 execution restarts |
|---|---:|---:|
| Dashboard requests time out after startup while the RPC answers | 5 | 0 |
| All requests to port 8545 time out from second 16 through second 92 | 1 | 1 |
| RPC returns HTTP 429 after startup while metrics stay healthy | 0 | 0 |

Lighthouse started once in each scenario. The supervisor still requires a valid PulseChain chain ID on startup. A live listener alone does not establish that the node can serve verified balances.

The build passed 42 mobile Python tests, 19 Git installer and shortcut tests and all 19 Go packages on Linux. Tests cover incorrect chain IDs, busy responses, timeouts, fast startup polling, body pruning, damaged stored records and repeated fee samples. The Git installer verified the local release archive and reused the installation on a second start.

### Mainnet check in ARM64 emulation

The test uses the packaged binaries with a fresh Eco data directory, automatic peer discovery and broadcast disabled. The initial consensus checkpoint and the signed peer directory are part of normal startup. There is no remote execution JSON-RPC endpoint.

In a fresh Eco run the first successful WPLS balance and decimals probe was observed 615 seconds after launch at block 28410870. Earlier SNAP connections did not return verifiable state. All 17 checks without a browser Origin header passed, including WPLS, HEX, PLSX and the PulseX V2 router. The browser extension preflight is a separate optional check. No transaction was signed or sent.

The last six probes at 15-second intervals all passed. Across 46 status samples over 690 seconds, both processes launched once and the supervisor reported no failed health checks. The final block was 28410877. Waiting for proofs is part of startup and this duration will vary by network and peer availability.

Physical Android screen-off behavior still needs to be retested after this update. A short successful run cannot establish round-the-clock availability.

## 0.3.1 beta · Lighthouse startup on restricted networks

A phone running 0.3.0 reported an initialized beacon database followed by a libp2p listener error, `rtnetlink socket closed`, and shutdown. Its execution peers remained connected.

We tested the ARM64 binaries under QEMU on Linux with new netlink sockets denied to the Lighthouse process. This exercises an interface restriction and does not reproduce the entire Android environment. The wildcard listener failed with a permission error. The same binary on the same connection restarted with a concrete local IPv4 listener, resumed the database and synced. The kernel error differed from the one on the phone.

With the 0.3.1 package and that restriction, a fresh Eco run first reported the local consensus API reachable at 33 seconds. The observed gap fell from 119 slots to zero by 79 seconds. The execution client followed mainnet blocks. These times are individual samples. Consensus startup subsequently succeeded on an affected phone. The test did not establish reliable execution with a locked screen.

The 19 Git launcher and shortcut tests and 38 mobile supervisor and diagnostic tests passed. Simulated network changes covered an offline start, missing or transient routes and a lasting address change that restarted only Lighthouse. The released ARM64 executables and libraries are byte-identical to 0.3.0. The networking change is in the Python supervisor.

## 0.3.0 beta · Original measurements

## Scope

All tests used a local loopback endpoint. The live checks read PulseChain mainnet data over P2P. There was no third-party JSON-RPC endpoint, wallet, signing or transaction submission. The mobile build had broadcast disabled. The initial consensus database used the configured PulseChain checkpoint. The signed DNS directory supplies discovery records, never balances. Like the upstream lite client, this release trusts its consensus source and does not execute every block independently.

The execution comparison ran sequentially under Linux in WSL. The upstream executable was built unmodified from v0.9.12 at commit 53fae7a302a043c1be6568d473bbd5489f98a83b for native amd64. The phone tests ran Linux ARM64 executables under QEMU on the same connection with a loopback test extension origin. All runs used Lighthouse-Pulse v2.5.1. Desktop Docker, an actual browser wallet, Android battery management and Homedroid were outside these tests.

## Comparing discovery paths

* With the ten default bootnodes, the upstream client recorded zero execution peers in all 71 status samples over five minutes. Lighthouse followed blocks. This observation is specific to the tested connection and time.
* In a diagnostic phone run, several nodes negotiated SNAP but sent no response, including to a test bytecode query that needed no state root. Three peers with current signed SNAP announcements reported full peer slots. A capability advertisement by itself does not establish state service.
* With 16 automatically discovered public SNAP records as bootstrap contacts, the unmodified upstream client reached its first sampled verified read after 44 seconds at block 28409701. This run used a separate empty execution directory and resumed consensus. No peer was granted trusted status. Availability and the database state differed between the sequential runs, so these are observations rather than speed benchmarks.

## ARM64 discovery test

An intermediate 0.3 build used automatic discovery with the test database, including three previously discovered candidate endpoints and no known proof provider. The first 100 balance attempts received no replies. The first successful sample was 152 seconds after launch at block 28409679 with eth/69 and SNAP connected. The local balance and WPLS decimals were verified. At block 28409680 all 18 wallet checks passed, including HEX.currentDay(), the PulseX V2 factory, token decimals and a view-call gas estimate. A receipt matched the requested transaction and block. The test confirmed that the local endpoint refused unrelated browser origins.

The startup monitor began about a minute after launch. It recorded six startup misses, then twelve successful reads at 15-second intervals, with mean latency 604 ms. A second overlapping monitor saw ten out of ten successes after startup. Do not combine these into a longer observation. The final package adds independent standby verification and cached discovery bootstrapping.

## Home profile with saved contacts

The Home test resumed an existing database after enabling the standby and bootstrapping changes. It ran before the additional sleep monitor and the Eco slot reservation were packaged. The first sampled successful WPLS balance and decimals read was 58 seconds after launch at block 28409716. All 18 wallet checks passed at block 28409717. Ten checks at 15-second intervals all passed over 136.4 seconds. The average time for each complete probe was 1.53 seconds. The monitor recorded two active, independently verified providers at the beginning and immediately before the controlled stop.

We requested a controlled stop of the test execution process while Lighthouse kept running. The supervisor launched a replacement. A sample showed readiness 31.6 seconds after the stop request. An end-to-end WPLS read finished 32.6 seconds after the request at block 28409734. Timing includes the test driver's polling delay. This measures a process restart, not screen lock or the duration of a network outage.

## Eco profile with no previous state

The packaged revision includes the suspend-aware launcher and keeps two Eco dial slots available for state providers. We ran a new Linux ARM64 instance with an empty data directory and no configured peers. First readiness was observed at 277 seconds and WPLS balance and decimals passed at block 28409784. The wallet check recorded 18 of 18 checks passing. The strict sampling tool recorded 5 successful reads over 5 samples, 0 gaps and 0 detected restarts. This exercised the tool in emulation without an Android screen.

## Local checks and limits

All 19 Linux Go packages passed. The targeted ARM64 run passed 37 top-level tests, the Python launcher and diagnostics passed 34 tests and the dashboard passed 21 simulated cases. We checked the dashboard and setup guide at phone widths in four languages. The loopback transport test used a real Go-Pulse SNAP handler with synthetic funded state. Further tests rejected incorrect and incomplete proofs, exercised replacement after disconnection and checked rejection of malformed standby replies. Host-side tests simulated suspended time and skipped observations.

The Git bootstrapper passed 13 additional offline tests, including interrupted downloads, checksum failures, cache repair and offline reuse. The distribution was rebuilt with clean build paths. A local install and a second start verified the release files, and the packaged supervisor passed its ARM64 runtime check under QEMU. The measurements above describe the mainnet test runs before that repackaging.

Do not treat these samples as a 24-hour availability figure. Test the actual phone with its screen locked and an independent monitor, through a Wi-Fi interruption, and after reopening Homedroid. Use the [screen lock instructions](docs/INSTALLATION.md#5-test-with-the-screen-locked) and leave transaction broadcast disabled during checks. These tests do not establish exchange, staking or wallet UI compatibility.
