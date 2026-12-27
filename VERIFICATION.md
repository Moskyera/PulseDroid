# PulseDroid verification

## 0.3.1 beta · Lighthouse startup on restricted networks

A phone running 0.3.0 reported an initialized beacon database followed by a libp2p listener error, `rtnetlink socket closed`, and shutdown. Its execution peers remained connected.

We tested the ARM64 binaries under QEMU on Linux with new netlink sockets denied to the Lighthouse process. This exercises an interface restriction and does not reproduce the entire Android environment. The wildcard listener failed with a permission error. The same binary on the same connection restarted with a concrete local IPv4 listener, resumed the database and synced. The kernel error differed from the one on the phone.

With the 0.3.1 package and that restriction, a fresh Eco run first reported the local consensus API reachable at 33 seconds. The observed gap fell from 119 slots to zero by 79 seconds. The execution client followed mainnet blocks. These times are individual samples. A physical phone retest, real network handover and long-duration locked-screen testing remain pending.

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
