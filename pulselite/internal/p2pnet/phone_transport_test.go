// PulseDroid additions, Apache-2.0.
package p2pnet

import (
	"sync/atomic"
	"testing"
	"time"

	"github.com/ethereum/go-ethereum/common"
	"github.com/ethereum/go-ethereum/consensus/beacon"
	"github.com/ethereum/go-ethereum/consensus/ethash"
	"github.com/ethereum/go-ethereum/core"
	"github.com/ethereum/go-ethereum/crypto"
	"github.com/ethereum/go-ethereum/eth/protocols/eth"
	"github.com/ethereum/go-ethereum/eth/protocols/snap"
	"github.com/ethereum/go-ethereum/p2p"
	"github.com/pulsechainlite/pulselite/internal/proof"
	"github.com/pulsechainlite/pulselite/internal/testutil"
	"github.com/pulsechainlite/pulselite/internal/verified"
)

// Keep the same phone client across a disconnect. The first server offers
// full SNAP state. Its replacement can serve trie nodes but no range snapshot.
func TestPhoneTransportVerifiedBalance(t *testing.T) {
	tc := testutil.NewChain(0)
	defer tc.DB.Close()
	defer tc.TrieDB.Close()
	opts := core.DefaultConfig()
	opts.TrieCleanLimit, opts.TrieDirtyLimit, opts.SnapshotLimit = 4, 4, 4
	bc, err := core.NewBlockChain(tc.DB, nil, beacon.New(ethash.NewFaker()), opts)
	if err != nil {
		t.Fatal(err)
	}
	defer bc.Stop()
	state, err := bc.StateAt(tc.Genesis.Root())
	if err != nil {
		t.Fatal(err)
	}
	want := state.GetBalance(tc.Sender)
	if want.IsZero() {
		t.Fatal("fixture sender must be funded")
	}

	n, err := New(Config{
		Name: "phone-test", DataDir: t.TempDir(), MaxPeers: 5, NetworkID: wireNetworkID,
		Chain: tc.Config, Genesis: tc.Genesis, Head: tc.Genesis.Header, DNSDiscovery: true,
	})
	if err != nil {
		t.Fatal(err)
	}
	// Enable the mobile request policy but start only the loopback transport.
	// Node.Start would also start the mobile DNS and DHT workers.
	n.srv.NoDiscovery, n.srv.Config.DiscoveryV4 = true, false
	n.srv.ListenAddr, n.srv.NodeDatabase = "127.0.0.1:0", ""
	if err := n.srv.Start(); err != nil {
		t.Fatal(err)
	}
	defer n.Stop()
	at := verified.BlockRef{Hash: tc.Genesis.Hash()}
	backend := &Backend{Node: n, RootOf: func(ref verified.BlockRef) (common.Hash, bool) {
		return tc.Genesis.Root(), ref == at
	}}

	check := func(t *testing.T, version uint, length uint64, status any, trieOnly bool) {
		var ranges, tries atomic.Int32
		reply := func(msg p2p.Msg) (uint64, any) {
			switch msg.Code {
			case snap.GetAccountRangeMsg:
				var req snap.GetAccountRangePacket
				if err := msg.Decode(&req); err != nil {
					t.Error(err)
					return 0, nil
				}
				ranges.Add(1)
				res := &snap.AccountRangePacket{ID: req.ID}
				if !trieOnly {
					res.Accounts, res.Proof = snap.ServiceGetAccountRangeQuery(bc, &req)
				}
				return snap.AccountRangeMsg, res
			case snap.GetTrieNodesMsg:
				var req snap.GetTrieNodesPacket
				if err := msg.Decode(&req); err != nil {
					t.Error(err)
					return 0, nil
				}
				tries.Add(1)
				nodes, err := snap.ServiceGetTrieNodesQuery(bc, &req, time.Now())
				if err != nil {
					t.Error(err)
					return 0, nil
				}
				return snap.TrieNodesMsg, &snap.TrieNodesPacket{ID: req.ID, Nodes: nodes}
			default:
				t.Errorf("unexpected SNAP request %d", msg.Code)
				return 0, nil
			}
		}
		key, err := crypto.GenerateKey()
		if err != nil {
			t.Fatal(err)
		}
		srv := &p2p.Server{Config: p2p.Config{
			PrivateKey: key, Name: "local-state-peer", MaxPeers: 5,
			ListenAddr: "127.0.0.1:0", NoDiscovery: true, NoDial: true,
			Protocols: []p2p.Protocol{
				{Name: eth.ProtocolName, Version: version, Length: length, Run: func(_ *p2p.Peer, rw p2p.MsgReadWriter) error {
					if err := remoteHandshake(rw, status); err != nil {
						return err
					}
					serve(rw, func(p2p.Msg) (uint64, any) { return 0, nil })
					return p2p.DiscQuitting
				}},
				{Name: snap.ProtocolName, Version: snap.SNAP1, Length: 8, Run: func(_ *p2p.Peer, rw p2p.MsgReadWriter) error {
					serve(rw, reply)
					return p2p.DiscQuitting
				}},
			},
		}}
		if err := srv.Start(); err != nil {
			t.Fatal(err)
		}
		defer srv.Stop()
		nd := srv.Self()
		if !nd.IP().IsLoopback() {
			t.Fatalf("refusing non-loopback peer %v", nd)
		}
		n.srv.AddPeer(nd)
		defer n.srv.RemovePeer(nd)
		waitFor(t, "eth and snap handshake", func() bool {
			e, s := n.PeerCount()
			return e == 1 && s == 1
		})
		if n.hasProof(time.Now()) {
			t.Fatal("unproven replacement counted as a state peer")
		}
		results, err := backend.Proofs(fetchCtx(t), at, []verified.ProofRequest{{Address: tc.Sender}})
		if err != nil {
			t.Fatal(err)
		}
		got, err := proof.VerifyAccount(tc.Genesis.Root(), tc.Sender, results[0])
		if err != nil {
			t.Fatal(err)
		}
		if got.Account == nil || !got.Account.Balance.Eq(want) {
			t.Fatalf("verified account %+v, want balance %v", got.Account, want)
		}
		if ranges.Load() == 0 || (tries.Load() > 0) != trieOnly {
			t.Fatalf("unexpected request path: ranges=%d tries=%d", ranges.Load(), tries.Load())
		}
		if !n.hasProof(time.Now()) {
			t.Fatal("verified balance did not count as a state proof")
		}
	}
	t.Run("eth69_account_range", func(t *testing.T) { check(t, eth.ETH69, 18, n.status69(), false) })
	waitFor(t, "disconnected state peer", func() bool {
		e, s := n.PeerCount()
		return e == 0 && s == 0 && !n.hasProof(time.Now())
	})
	t.Run("eth68_trie_fallback", func(t *testing.T) { check(t, eth.ETH68, 17, n.status(), true) })
	stats := n.PeerDiagnostics()
	if stats["validProofs"] != 2 || stats["emptyReplies"] < 1 ||
		stats["accountAttempts"] != stats["accountReplies"] || stats["accountReplies"] < 3 {
		t.Fatalf("incorrect SNAP diagnostic totals: %v", stats)
	}
}
